import csv
import os
import logging
import pydicom
import base64
from django.conf import settings
from tesi_django.dicom.dicom_handler import download_instance
from tesi_django.dicom.helpers import format_patient_name
from tesi_django.dicom.network_utils import get_instances, get_patient_id, get_series, get_studies
from tesi_django.utils import decryption
from tesi_django.utils.crypto_utils import (
    anonymize_date,
    anonymize_time,
    encrypt_value,
    hash_value,
    partially_encrypt_institution_name,
    partially_encrypt_uid,
    anonymize_referenced_sop_instance_uid,
    save_new_key
)
from tesi_django.utils.decryption import decrypt_base64_value, decrypt_fields, decrypt_person_name, decrypt_value, decrypt_with_offset, partially_decrypt_uid

# Configurazione del logging usando i parametri di settings
logging.basicConfig(
    filename=settings.DICOM_LOG_FILE,
    level=getattr(logging, settings.DICOM_LOG_LEVEL),
    format='%(asctime)s - %(levelname)s - %(message)s'
)

def generate_pseudonymized_ids(patient_names, patient_data):
    """
    Genera l'ID pseudonimizzato per ogni paziente, mantenendo una mappatura agli ID originali.

    Args:
        patient_names (list):  Lista dei nomi dei pazienti da pseudonimizzare.
        patient_data (dict): Dizionario che mappa i nomi dei pazienti ai loro PatientID originali.
    
    Returns:
        pseudonym_map (dict): Mappa i nomi dei pazienti originali ai loro ID psudonimizzati.
        patient_id_mapping (dict): Mappa gli ID pseudonimizzati agli ID originali.
    """
    pseudonym_map = {}
    patient_id_mapping = {}  # Mappatura in memoria
    for index, name in enumerate(patient_names, start=1):
        pseudonym_id = f"{index:03}"  # Formatta come 001, 002, etc.
        pseudonym_map[name] = pseudonym_id
        # Utilizza il dizionario 'patient_data' che mappa i nomi ai PatientID originali
        original_id = patient_data.get(name)
        if original_id:
            patient_id_mapping[pseudonym_id] = original_id
    logging.debug(f"Pseudonym map generated: {pseudonym_map}")
    return pseudonym_map, patient_id_mapping

def save_pseudonym_map(pseudonym_map, output_path):
    """
    Salva una mappa di pseudonimi dei pazienti in un file CSV, adattando i nomi per l'uso in Excel.
    
    Args:
        pseudonym_map (dict): Mappa i nomi originali dei pazienti ai loro ID psudonimizzati.
        output_path (str): Percorso in cui verrà salvato il file contenente la mappa.

    Returns:
        None
    """
    with open(output_path, 'w', newline='', encoding='utf-8') as f:
        f.write("sep=;\n")  # Specifica il separatore ';' per Excel
        writer = csv.writer(f, delimiter=';')
        writer.writerow(['PatientName', 'PseudonymizedID'])
        for patient_name, pseudonym_id in pseudonym_map.items():
            clean_name = patient_name.replace('_', ' ') # Rimuove gli underscore e li sostituisce con spazi
            writer.writerow([clean_name, f'="{pseudonym_id}"'])  # Inserisce l'ID in una formula Excel per mantenere gli zeri iniziali
    logging.info(f"Pseudonym map saved to {output_path}")

def generate_patient_folder_name(normalized_name, anonymization_type, key):
    """
    Genera il nome di una cartella per un paziente in base al tipo di anonimizzazione specificato.

    Args:
        normalized_name (str): Il nome normalizzato del paziente.
        anonymization_type (str): Tipo di anonimizzazione da applicare ('partial', 'irreversible' o 'clear').
        key (bytes): Chiave AES usata per generare il nome nel caso della pseudonimizzazione.
    
    Returns:
        str: Il nome della cartella generato in base al tipo di anonimizzazione.
    """
    if anonymization_type == 'irreversible':
        hashed_patient_name = hash_value(normalized_name)
        folder_name = hashed_patient_name[:16]
    elif anonymization_type == 'partial':
        encrypted_patient_name = encrypt_value(key, normalized_name)
        folder_name = encrypted_patient_name.hex()[:24]
    elif anonymization_type == 'clear':
        folder_name = normalized_name
    else:
        logging.error(f"Unknown anonymization type: {anonymization_type}")
        return None
    
    logging.debug(f"Generated folder name for patient '{normalized_name}': {folder_name}")
    return folder_name

def anonymize_dicom(dicom_file, patient_name, pseudonymized_id, key, anonymization_type):
    """
    Anonimizza un file DICOM in base al tipo di anonimizzazione specificato.

    Args:
        dicom_file (str): Percorso del file DICOM da anonimizzare.
        patient_name (str): Nome del paziente.
        pseudonymized_id (str): ID pseudonimizzato del paziente.
        key (bytes): Chiave AES usata per generare il nome nel caso della pseudonimizzazione.
        anonymization_type (str): Tipo di anonimizzazione da applicare ('clear', 'partial', 'irreversible').

    Returns:
        FileDataset: Dataset DICOM anonimizzato.
    """
        
    ds = pydicom.dcmread(dicom_file)
    sensitive_tags = settings.SENSITIVE_DICOM_TAGS
    logging.debug(f"Starting anonymization for file: {dicom_file}")

    if anonymization_type == 'clear':
        return ds

    def partial_anonymization(tag, value):
        if tag == 'PatientName' and value:
            ds.PatientName = encrypt_value(key, str(value)).hex()
            logging.debug(f"Anonymized PatientName: {ds.PatientName}")
        elif tag == 'PatientID' and value:
            ds.PatientID = pseudonymized_id
            logging.debug(f"Anonymized PatientID: {ds.PatientID}")
        elif tag == 'PatientBirthDate' and value:
            ds.PatientBirthDate = f"{value[:4]}0101"
            encrypted_birth_date = encrypt_value(key, value)
            ds.add_new((0x0011, 0x1010), 'LT', base64.b64encode(encrypted_birth_date).decode('utf-8'))
            logging.debug(f"Anonymized PatientBirthDate: {ds.PatientBirthDate}")
        elif tag in ['StudyDate', 'SeriesDate', 'AcquisitionDate', 'ContentDate', 'InstanceCreationDate'] and value:
            setattr(ds, tag, anonymize_date(value))
        elif tag in ['StudyTime', 'SeriesTime', 'AcquisitionTime', 'ContentTime'] and value:
            setattr(ds, tag, anonymize_time(value))
        elif tag == 'AccessionNumber' and value:
            ds.AccessionNumber = encrypt_value(key, value).hex()
        elif tag == 'InstitutionName' and value:
            ds.InstitutionName = partially_encrypt_institution_name(value, key)
        elif tag == 'InstanceCreationDate' and value:
            ds.InstanceCreationDate = anonymize_date(value)
        elif tag == 'InstanceCreationTime' and value:
            ds.InstanceCreationTime = anonymize_time(value)
        elif tag in ['InstitutionAddress', 'ReferringPhysicianName', 'OtherPatientIDs', 'IssuerOfPatientID',
                    'PatientAddress', 'DeviceSerialNumber', 'AdmissionID', 'StudyID', 'PatientComments',
                    'ImageComments'] and value:
            setattr(ds, tag, encrypt_value(key, str(value)).hex())
        elif tag in ['SOPInstanceUID', 'StudyInstanceUID', 'SeriesInstanceUID'] and value:
            setattr(ds, tag, partially_encrypt_uid(key, str(value)))
        elif tag == 'MediaStorageSOPInstanceUID' and value:
            ds.MediaStorageSOPInstanceUID = encrypt_value(key, value).hex()

    def irreversible_anonymization(tag, value):
        if tag == 'PatientName' and value:
            ds.PatientName = hash_value(patient_name)
            logging.debug(f"Irreversibly anonymized PatientName: {ds.PatientName}")
        elif tag == 'PatientID' and value:
            ds.PatientID = pseudonymized_id
            logging.debug(f"Irreversibly anonymized PatientID: {ds.PatientID}")
        elif tag == 'PatientBirthDate' and value:
            ds.PatientBirthDate = f"{value[:4]}0101"
            logging.debug(f"Irreversibly anonymized PatientBirthDate: {ds.PatientBirthDate}")
        elif tag == 'InstanceCreationDate' and value:
            ds.InstanceCreationDate = '19900101'  # Imposta data fissa
        elif tag == 'InstanceCreationTime' and value:
            ds.InstanceCreationTime = '000000'  # Imposta orario fisso
        elif tag in ['StudyDate', 'SeriesDate', 'AcquisitionDate', 'ContentDate'] and value:
            setattr(ds, tag, '19900101')  # Imposta al 1 gennaio 1990
        elif tag in ['StudyTime', 'SeriesTime', 'AcquisitionTime', 'ContentTime'] and value:
            setattr(ds, tag, '000000')  # Imposta l'orario a 00:00:00
        elif tag in ['AccessionNumber', 'InstitutionName', 'InstitutionAddress', 'ReferringPhysicianName',
                    'OtherPatientIDs', 'IssuerOfPatientID', 'PatientAddress', 'DeviceSerialNumber', 'AdmissionID',
                    'StudyID', 'PatientComments', 'ImageComments'] and value:
            setattr(ds, tag, hash_value(str(value)))
        elif tag in ['SOPInstanceUID', 'StudyInstanceUID', 'SeriesInstanceUID'] and value:
            setattr(ds, tag, hash_value(value))
        elif tag == 'MediaStorageSOPInstanceUID' and value:
            ds.MediaStorageSOPInstanceUID = hash_value(value)

    for tag in sensitive_tags:
        value = getattr(ds, tag, None)
        if value:
            if anonymization_type == 'partial':
                partial_anonymization(tag, value)
            elif anonymization_type == 'irreversible':
                irreversible_anonymization(tag, value)

    anonymize_referenced_sop_instance_uid(ds, key, anonymization_type)
    if 'MediaStorageSOPInstanceUID' in ds.file_meta:
        ds.file_meta.MediaStorageSOPInstanceUID = ds.SOPInstanceUID
        logging.debug(f"Updated MediaStorageSOPInstanceUID: {ds.file_meta.MediaStorageSOPInstanceUID}")

    logging.debug(f"Completed anonymization for file: {dicom_file}")
    return ds

def decrypt_patient_name(encrypted_name_hex, key):
    """
    Decifra il nome del paziente, cifrato in formato esadecimale.

    Args:
        encrypted_name_hex (str): Nome del paziente cifrato in esadecimale.
        key (bytes): Chiave di decifratura.

    Returns:
        str: Nome del paziente decifrato.
    """
    return decrypt_person_name(encrypted_name_hex, key)

def decrypt_patient_id(pseudonymized_id, patient_id_mapping):
    """
    Restituisce l'ID originale del paziente a partire dal suo ID pseudonimizzato.
    
    Args:
        pseudonymized_id (str): ID pseudonimizzato del paziente.
        patient_id_mapping (dict): Mappa degli ID pseudonimizzati agli ID originali del paziente.

    Returns:
        str o None:  ID originale del paziente se disponibile, altrimenti None.
    """
    return patient_id_mapping.get(pseudonymized_id, None)

def decrypt_birth_date(encrypted_birth_date_base64, key):
    """
    Decifra la data di nascita del paziente, cifrata in base64.

    Args:
        encrypted_birth_date_base64 (str): Data di nascita del paziente cifrata in base64.
        key (bytes): Chiave di decifratura.

    Returns:
        str: Data di nascita del paziente decifrata.
    """
    return decrypt_base64_value(encrypted_birth_date_base64, key)

def decrypt_referring_physician_name(encrypted_rpn_hex, key):
    """
    Decifra il nome del medico referente, cifrato in formato esadecimale.

    Args:
        encrypted_rpn_hex (str): Nome del medico referente cifrato in esadecimale.
        key (bytes): Chiave di decifratura.

    Returns:
        str: Nome del medico referente decifrato.
    """
    return decrypt_person_name(encrypted_rpn_hex, key)

def decrypt_issuer_of_patient_id(encrypted_iopid_hex, key):
    """
    Decifra l'issuer dell'ID del paziente, cifrato in formato esadecimale.

    Args:
        encrypted_iopid_hex (str): Issuer dell'ID del paziente cifrato in esadecimale.
        key (bytes): Chiave di decifratura.

    Returns:
        str: Issuer dell'ID del paziente decifrato.
    """
    return decrypt_value(encrypted_iopid_hex, key)

def decrypt_other_patient_ids(encrypted_opid_hex, key):
    """
    Decifra altri ID del paziente, cifrati in formato esadecimale.

    Args:
        encrypted_opid_hex (str): Altri ID del paziente cifrati in esadecimale.
        key (bytes): Chiave di decifratura.

    Returns:
        str: Altri ID del paziente decifrati.
    """
    return decrypt_value (encrypted_opid_hex, key)

def decrypt_patient_address(encrypted_address_hex, key):
    """
    Decifra l'indirizzo del paziente, cifrato in formato esadecimale.

    Args:
        encrypted_address_hex (str): Indirizzo del paziente cifrato in esadecimale.
        key (bytes): Chiave di decifratura.

    Returns:
        str: Indirizzo del paziente decifrato.
    """
    return decrypt_value(encrypted_address_hex, key)

def decrypt_patient_comments(encrypted_comments_hex, key):
    """
    Decifra i commenti associati al paziente, cifrati in formato esadecimale.

    Args:
        encrypted_comments_hex (str): Commenti cifrati in esadecimale.
        key (bytes): Chiave di decifratura.

    Returns:
        str: Commenti sul paziente decifrati.
    """
    return decrypt_value(encrypted_comments_hex, key)

def decrypt_device_serial_number(encrypted_dsn_hex, key):
    """
    Decifra il numero seriale del dispositivo medico, cifrato in formato esadecimale.

    Args:
        encrypted_dsn_hex (str): Numero seriale del dispositivo cifrato in esadecimale.
        key (bytes): Chiave di decifratura.

    Returns:
        str: Numero seriale del dispositivo decifrato.
    """
    return decrypt_value(encrypted_dsn_hex, key)

def decrypt_accession_number(encrypted_accession_hex, key):
    """
    Decifra il numero di accesso, cifrato in formato esadecimale.

    Args:
        encrypted_accession_hex (str): Numero di accesso cifrato in esadecimale.
        key (bytes): Chiave di decifratura.

    Returns:
        str: Numero di accesso decifrato.
    """
    return decrypt_value(encrypted_accession_hex, key)

def decrypt_institution_name(encrypted_name_hex, key):
    """
    Decifra il nome dell'istituzione, cifrato in formato esadecimale.

    Args:
        encrypted_name_hex (str): Nome dell'istituzione cifrato in esadecimale.
        key (bytes): Chiave di decifratura.

    Returns:
        str: Nome dell'istituzione decifrato.
    """
    return decryption.decrypt_institution_name(encrypted_name_hex, key)

def decrypt_institution_address(encrypted_address_hex, key):
    """
    Decifra l'indirizzo dell'istituzione, cifrato in formato esadecimale.

    Args:
        encrypted_address_hex (str): Indirizzo dell'istituzione cifrato in esadecimale.
        key (bytes): Chiave di decifratura.

    Returns:
        str: Indirizzo dell'istituzione decifrato.
    """
    return decrypt_value(encrypted_address_hex, key)

def decrypt_study_id(encrypted_study_id_hex, key):
    """
    Decifra l'ID dello studio, cifrato in formato esadecimale.

    Args:
        encrypted_study_id_hex (str): ID dello studio cifrato in esadecimale.
        key (bytes): Chiave di decifratura.

    Returns:
        str: ID dello studio decifrato.
    """
    return decrypt_value(encrypted_study_id_hex, key)

def decrypt_image_comments(encrypted_image_comments_hex, key):
    """
    Decifra i commenti sull'immagine, cifrati in formato esadecimale.

    Args:
        encrypted_image_comments_hex (str): Commenti sull'immagine cifrati in esadecimale.
        key (bytes): Chiave di decifratura.

    Returns:
        str: Commenti sull'immagine decifrati.
    """
    return decrypt_value(encrypted_image_comments_hex, key)

def decrypt_admission_id(encrypted_admission_id_hex, key):
    """
    Decifra l'ID di ammissione, cifrato in formato esadecimale.

    Args:
        encrypted_admission_id_hex (str): ID di ammissione cifrato in esadecimale.
        key (bytes): Chiave di decifratura.

    Returns:
        str: ID di ammissione decifrato.
    """
    return decrypt_value(encrypted_admission_id_hex, key)

def decrypt_sop_instance_uid(encrypted_uid_hex, key):
    """
    Decifra parzialmente l'UID dell'istanza SOP, cifrato in formato esadecimale.

    Args:
        encrypted_uid_hex (str): UID dell'istanza SOP cifrato in esadecimale.
        key (bytes): Chiave di decifratura.

    Returns:
        str: UID dell'istanza SOP parzialmente decifrato.
    """
    return partially_decrypt_uid(encrypted_uid_hex, key)

def decrypt_media_storage_sop_instance_uid(encrypted_uid_hex, key):
    """
    Decifra parzialmente l'UID di storage media dell'istanza SOP, cifrato in formato esadecimale.

    Args:
        encrypted_uid_hex (str): UID di storage media dell'istanza SOP cifrato in esadecimale.
        key (bytes): Chiave di decifratura.

    Returns:
        str: UID di storage media dell'istanza SOP parzialmente decifrato.
    """
    return partially_decrypt_uid(encrypted_uid_hex, key)

def decrypt_date(camouflaged_date, offset_days):
    """
    Decifra una data camuffata, riportandola alla sua forma originale usando un offset di giorni.

    Args:
        camouflaged_date (str): Data camuffata.
        offset_days (int): Numero di giorni di offset usati per la camuffatura.

    Returns:
        str: Data decifrata, corretta secondo l'offset specificato.
    """
    return decrypt_with_offset(camouflaged_date, offset_days, "date")

def decrypt_time(camouflaged_time, offset_minutes):
    """
    Decifra un orario camuffato, riportandolo alla sua forma originale usando un offset di minuti.

    Args:
        camouflaged_time (str): Orario camuffato.
        offset_minutes (int): Numero di minuti di offset usati per la camuffatura.

    Returns:
        str: Orario decifrato, corretto secondo l'offset specificato.
    """
    return decrypt_with_offset(camouflaged_time, offset_minutes, "time")

def decrypt_study_instance_uid(encrypted_uid_hex, key):
    """
    Decifra parzialmente l'UID dello studio DICOM, cifrato in formato esadecimale.

    Args:
        encrypted_uid_hex (str): UID dello studio DICOM cifrato in esadecimale.
        key (bytes): Chiave di decifratura.

    Returns:
        str: UID dello studio DICOM parzialmente decifrato.
    """
    return partially_decrypt_uid(encrypted_uid_hex, key)

def decrypt_series_instance_uid(encrypted_uid_hex, key):
    """
    Decifra parzialmente l'UID della serie DICOM, cifrato in formato esadecimale.

    Args:
        encrypted_uid_hex (str): UID della serie DICOM cifrato in esadecimale.
        key (bytes): Chiave di decifratura.

    Returns:
        str: UID della serie DICOM parzialmente decifrato.
    """
    return partially_decrypt_uid(encrypted_uid_hex, key)

def process_patient(patient_name, original_id, studies_url, series_url, instances_url, pseudonymized_id, key, anonymization_type, general_folder, patient_id_mapping):
    """
    Elabora i dati di un paziente, gestendo la creazione della cartella del paziente e il recupero e l'elaborazione dei suoi studi DICOM.

    Args:
        patient_name (str): Il nome del paziente.
        original_id (str): L'ID originale del paziente usato per recuperare i suoi studi DICOM.
        studies_url (str): URL da cui recuperare gli studi DICOM associati a un paziente.
        series_url (str): URL da cui recuperare le istanze della serie.
        instances_url (str): URL da cui recuperare le istanze della serie.
        pseudonymized_id (str): ID pseudonimizzato del paziente.
        key (bytes): Chiave AES utilizzata per la cifratura nel caso di pseudonimizzazione.
        anonymization_type (str): Tipo di anonimizzazione da applicare ('partial', 'irreversible' o 'clear').
        general_folder (str): La cartella generale in cui verranno create le cartelle dei pazienti.
        patient_id_mapping (dict): Mappa degli ID pseudonimizzati agli ID originali del paziente.

    Returns:
        None
    """

    patient_folder_name = generate_patient_folder_name(patient_name, anonymization_type, key)
    if not patient_folder_name:
        logging.error("Error generating patient folder name.")
        return

    patient_folder = os.path.join(general_folder, patient_folder_name)
    os.makedirs(patient_folder, exist_ok=True)
    if not os.path.exists(patient_folder):
        logging.error(f"Error: Unable to create folder {patient_folder}")
        return

    # Usa l'ID originale per cercare gli studi sul server
    try:
        studies = get_studies(original_id, studies_url)
        logging.info(f"Found {len(studies)} studies for original Patient ID {original_id}.")
    except Exception as e:
        logging.error(f"Failed to retrieve studies for Patient ID {original_id}: {e}")
        return

    for study in studies:
        process_study(study, patient_folder, series_url, instances_url, patient_name, pseudonymized_id, key, anonymization_type, patient_id_mapping)

def process_series(series, study_uid, study_folder, instances_url, patient_name, pseudonymized_id, key, anonymization_type, patient_id_mapping):
    """
    Processa una serie DICOM in base al tipo di anonimizzazione, salvando ciascuna serie in una cartella specifica.

    Args:
        series (dict): Dizionario contenente i dati della serie DICOM, incluso l'UID della serie.
        study_uid (str): L'UID dello studio DICOM associato alla serie.
        study_folder (str): Percorso della cartella di destinazione per lo studio DICOM.
        instances_url (str): URL da cui recuperare le istanze della serie.
        patient_name (str): Il nome del paziente associato alla serie.
        pseudonymized_id (str): ID pseudonimizzato del paziente.
        key (bytes): Chiave AES per la cifratura parziale dell'UID relativo alla serie.
        anonymization_type (str): Tipo di anonimizzazione da applicare ('partial', 'irreversible' o 'clear').
        patient_id_mapping (dict): Mappa degli ID pseudonimizzati agli ID originali del paziente.


    Returns:
        None
    """
        
    series_uid = series['0020000E']['Value'][0]
    if anonymization_type == 'partial':
        encrypted_series_uid = partially_encrypt_uid(key, series_uid)
        series_folder_name = encrypted_series_uid[:30]
    elif anonymization_type == 'irreversible':
        hashed_series_uid = hash_value(series_uid)
        series_folder_name = hashed_series_uid[:30]
    elif anonymization_type == 'clear':
        series_folder_name = series_uid
    else:
        logging.error(f"Unknown anonymization type: {anonymization_type}")
        return

    series_folder = os.path.join(study_folder, series_folder_name)
    os.makedirs(series_folder, exist_ok=True)

    try:
        instances = get_instances(study_uid, series_uid, instances_url)
        #logging.info(f"Found {len(instances)} instances in Series {series_uid}.")
    except Exception as e:
        logging.error(f"Failed to retrieve instances for Series UID {series_uid}: {e}")
        return

    for instance in instances:
        logging.debug(f"Processing instance with SOPInstanceUID {instance['00080018']['Value'][0]} in Series UID {series_uid}")
        process_instance(instance, study_uid, series_uid, series_folder, patient_name, pseudonymized_id, key, anonymization_type, patient_id_mapping)

def process_instance(instance, study_uid, series_uid, series_folder, patient_name, pseudonymized_id, key, anonymization_type, patient_id_mapping):
    """
    Scarica e anonimizza un'istanza DICOM in base al tipo di anonimizzazione specificato.

    Args:
        instance (dict): Dizionario contenente i dati dell'istanza DICOM.
        study_uid (str): UID dello studio DICOM associato all'istanza.
        series_uid (str): UID della serie DICOM che contiene l'istanza.
        series_folder (str): Percorso della cartella di destinazione dove salvare l'istanza.
        patient_name (str): Nome del paziente associato all'istanza.
        pseudonymized_id (str): ID pseudonimizzato del paziente.
        key (bytes): Chiave AES utilizzata per la cifratura nel caso di pseudonimizzazione.
        anonymization_type (str): Tipo di anonimizzazione da applicare ('partial', 'ir
        patient_id_mapping (dict): Mappa degli ID pseudonimizzati agli ID originali del paziente.

    Returns:
        None
    """
    sop_instance_uid = instance['00080018']['Value'][0]

    # Determina il nome del file per l'istanza
    if anonymization_type == 'clear':
        instance_file_name = f"{sop_instance_uid}.dcm"
    elif anonymization_type == 'irreversible':
        if len(sop_instance_uid) > 30:
            clear_part = sop_instance_uid[:30]
            hashed_part = hash_value(sop_instance_uid[30:])
            instance_file_name = f"{clear_part}{hashed_part[:10]}.dcm"
        else:
            instance_file_name = f"{hash_value(sop_instance_uid)[:30]}.dcm"
    else:
        encrypted_instance_uid = partially_encrypt_uid(key, sop_instance_uid)
        instance_file_name = f"{encrypted_instance_uid[:30]}.dcm"

    output_path = os.path.join(series_folder, instance_file_name)
    temp_path = os.path.join(series_folder, f"temp_{instance_file_name}")

    # Scarica l'istanza e applica l'anonimizzazione
    try:
        if anonymization_type == 'clear':
            download_instance(study_uid, series_uid, sop_instance_uid, output_path)
            logging.info(f'Downloaded DICOM instance {sop_instance_uid} in clear mode to {output_path}')
            return

        logging.debug(f"Downloading instance to temporary path: {temp_path}")
        download_instance(study_uid, series_uid, sop_instance_uid, temp_path)
        
        # Applica l'anonimizzazione
        anonymized_ds = anonymize_dicom(temp_path, patient_name, pseudonymized_id, key, anonymization_type)
        anonymized_ds.save_as(output_path)

        # Decifratura dei campi se il tipo di anonimizzazione è 'partial'
        if anonymization_type == 'partial':
            decrypted_values = decrypt_fields(anonymized_ds, key, patient_id_mapping)

            # Decifra il campo 'PatientBirthDate' se presente e crittografato
            if 'PatientBirthDate' in anonymized_ds and anonymized_ds.get((0x0011, 0x1010)):
                anonymized_ds.PatientBirthDate = decrypt_birth_date(anonymized_ds[(0x0011, 0x1010)].value, key)
            
            # Decifra il campo 'MediaStorageSOPInstanceUID' se presente e crittografato
            if 'MediaStorageSOPInstanceUID' in anonymized_ds.file_meta and anonymized_ds.file_meta.MediaStorageSOPInstanceUID:
                decrypted_media_sop_uid = partially_decrypt_uid(anonymized_ds.file_meta.MediaStorageSOPInstanceUID, key)
                if decrypted_media_sop_uid:
                    anonymized_ds.file_meta.MediaStorageSOPInstanceUID = decrypted_media_sop_uid
            
            # Aggiorna i campi decifrati nel dataset DICOM
            for field, decrypted_value in decrypted_values.items():
                if decrypted_value:
                    setattr(anonymized_ds, field, decrypted_value)

            # Salva la versione decifrata per riferimento
            decrypted_output_path = os.path.join(series_folder, f"decrypted_{instance_file_name}")
            try:
                anonymized_ds.save_as(decrypted_output_path)
                logging.info(f"Saved decrypted DICOM file to {decrypted_output_path}")
            except Exception as e:
                logging.error(f"Failed to save decrypted DICOM file: {e}")
        
    except Exception as e:
        logging.error(f"Failed to download or anonymize instance {sop_instance_uid} in Series UID {series_uid}: {e}")
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)
            logging.debug(f"Temporary file removed: {temp_path}")

def process_study(study, patient_folder, series_url, instances_url, patient_name, pseudonymized_id, key, anonymization_type, patient_id_mapping):
    """
    Elabora uno studio DICOM e gestisce la creazione di cartelle per le serie, basandosi sul tipo di anonimizzazione specificato.    
    
    Args:
    study (dict): Dizionario contenente i dati dello studio DICOM, incluso l'UID dello studio.
    patient_folder (str):  Percorso della cartella del paziente, in cui salvare gli studi.
    series_url (str): URL da cui recuperare le istanze della serie.
    instances_url (str): URL da cui recuperare le istanze della serie.
    patient_name (str): Nome del paziente associato allo studio.
    pseudonymized_id (str): ID pseudonimizzato del paziente.
    key (bytes): Chiave AES per la cifratura parziale dell'UID relativo allo studio.
    anonymization_type (str):  Tipo di anonimizzazione da applicare ('partial', 'irreversible' o 'clear').
    patient_id_mapping (dict): Mappa degli ID pseudonimizzati agli ID originali del paziente.

    Returns:
        None
    """
    
    study_uid = study['0020000D']['Value'][0]  # Estrae l'UID dello studio

    # Applica la cifratura parziale se l'anonimizzazione è 'partial'
    if anonymization_type == 'partial':
        encrypted_study_uid = partially_encrypt_uid(key, study_uid)
        # Limita la lunghezza del nome della cartella a 30 caratteri
        study_folder_name = encrypted_study_uid[:30]
    elif anonymization_type == 'irreversible':
        hashed_study_uid = hash_value(study_uid)
        study_folder_name  = hashed_study_uid[:30] # Limita la lunghezza a 30 caratteri anche per l'anonimizzazione irreversibile
    elif anonymization_type == 'clear':
        study_folder_name = study_uid
    else:
        logging.error(f"Unknown anonymization type: {anonymization_type}")
        return

    # Definisce il percorso della cartella dello studio
    study_folder = os.path.join(patient_folder, study_folder_name)
    os.makedirs(study_folder, exist_ok=True)  # Crea la cartella se non esiste

    series_list = get_series(study_uid, series_url)
    logging.info(f"Found {len(series_list)} series in Study {study_uid}.")

    for series in series_list:
        process_series(series, study_uid, study_folder, instances_url, patient_name, pseudonymized_id, key, anonymization_type, patient_id_mapping)

def process_patient_list(csv_file, patients_url, studies_url, series_url, instances_url, anonymization_type):
    """
    Elabora un file CSV caricato contenente nomi di pazienti, cerca ciascun paziente in un server,
    genera una mappa di pseudonimi e procede con il download dei file DICOM associati,
    a meno che il tipo di anonimizzazione non sia 'clear'.

    Args:
        csv_file (file): File CSV caricato contenente i nomi dei pazienti.
        patients_url (str): URL da cui recuperare i pazienti.
        studies_url (str): URL da cui recuperare gli studi DICOM associati a un paziente.
        series_url (str): URL da cui recuperare le serie all'interno degli studi.
        instances_url (str): URL da cui recuperare le istanze all'interno delle serie.
        anonymization_type (str): Tipo di anonimizzazione da applicare ('partial', 'irreversible', 'clear').

    Returns:
        Dict: Dizionario contenente le liste dei pazienti trovati e non trovati,
        il percorso dei file DICOM e la mappa dei pseudonimi salvata, se applicabile.
    """
    dicom_save_path = os.path.join(settings.MEDIA_ROOT, 'dicom_files')
    os.makedirs(dicom_save_path, exist_ok=True)
    absolute_dicom_save_path = os.path.abspath(dicom_save_path)
    
    decoded_file = csv_file.read().decode('utf-8').splitlines()
    reader = csv.reader(decoded_file)
    next(reader, None)  # Salta l'intestazione

    found_patients = []      # Lista dei pazienti trovati
    not_found_patients = []  # Lista dei pazienti non trovati
    patient_data = {}        # Dizionario per memorizzare il nome e il PatientID dei pazienti trovati

    for row in reader:
        patient_name = row[0].strip()
        formatted_name = format_patient_name(patient_name)
        
        logging.debug(f"Searching for patient '{formatted_name}' on the server.")
        try:
            patient_id = get_patient_id(patient_name, patients_url)
            if patient_id:
                found_patients.append(formatted_name)
                patient_data[formatted_name] = patient_id
                logging.info(f"Patient '{formatted_name}' found with ID '{patient_id}'.")
            else:
                not_found_patients.append(formatted_name)
        except Exception as e:
            logging.error(f"Error while searching for patient '{formatted_name}': {e}")

    if anonymization_type != 'clear':
        # Genera la mappa di pseudonimi e la mappatura in memoria
        pseudonym_map, patient_id_mapping = generate_pseudonymized_ids(found_patients, patient_data)
        logging.debug(f"Pseudonym map created: {pseudonym_map}")

        # Salva la mappa degli pseudonimi in un file CSV per riferimento
        pseudonym_map_path = os.path.join(absolute_dicom_save_path, "pseudonym_map.csv")
        save_pseudonym_map(pseudonym_map, pseudonym_map_path)
    else:
        # Se il tipo di anonimizzazione è 'clear', non c'è bisogno di generare una mappa dei pseudonimi
        patient_id_mapping = {name: data for name, data in patient_data.items()}
        pseudonym_map_path = None

    # Procedi con il download e l'anonimizzazione dei file DICOM usando gli pseudonimi
    for patient_name, patient_id in patient_data.items():
        pseudonymized_id = pseudonym_map.get(patient_name, patient_id) if anonymization_type != 'clear' else patient_id
        logging.info(f"Processing patient '{patient_name}' with pseudonymized ID '{pseudonymized_id}'.")

        key = save_new_key() if anonymization_type != 'clear' else None
        process_patient(
            patient_name,
            patient_id,  # Usa l'ID originale per il server
            studies_url,
            series_url,
            instances_url,
            pseudonymized_id,  # Usa ID pseudonimizzato per i file locali se non 'clear'
            key,
            anonymization_type,
            absolute_dicom_save_path,
            patient_id_mapping  # Passa la mappatura in memoria
        )

    # Restituisce i dettagli dei pazienti trovati, non trovati e il percorso del CSV pseudonimizzato, se creato
    return {
        "found_patients": found_patients,
        "not_found_patients": not_found_patients,
        "dicom_save_path": absolute_dicom_save_path,
        "pseudonym_map_path": pseudonym_map_path
    }
