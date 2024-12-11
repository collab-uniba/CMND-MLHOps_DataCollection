import csv
import os
import boto3
import pydicom
import base64
import environ
from tesi import settings
from django.conf import settings
from tesi_django.dicom.dicom_handler import download_instance
from tesi_django.dicom.helpers import format_patient_name
from tesi_django.dicom.network_utils import get_instances, get_patient_id, get_series, get_studies
from tesi_django.utils import decryption
from tesi_django.utils.crypto_utils import (
    anonymize_date,
    anonymize_time,
    encrypt_value_with_kms,
    hash_value,
    partially_encrypt_institution_name_with_kms,
    partially_encrypt_uid_with_kms,
    anonymize_referenced_sop_instance_uid,
)
from tesi_django.utils.decryption import decrypt_base64_value, decrypt_fields, decrypt_person_name, decrypt_value_with_kms, decrypt_with_offset, partially_decrypt_uid

# Carica le variabili d'ambiente dal file .env
env = environ.Env()
environ.Env.read_env()  # Legge il file .env

# Carica le variabili AWS_KMS_KEY_ID e AWS_REGION dal file .env
AWS_KMS_KEY_ID = env('AWS_KMS_KEY_ID')
AWS_REGION = env('AWS_REGION')

key_id = AWS_KMS_KEY_ID
kms_client = boto3.client('kms', region_name=AWS_REGION)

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

def generate_patient_folder_name(normalized_name, anonymization_type, key_id=None):
    """
    Genera il nome di una cartella per un paziente in base al tipo di anonimizzazione specificato.

    Args:
        normalized_name (str): Il nome normalizzato del paziente.
        anonymization_type (str): Tipo di anonimizzazione da applicare ('partial', 'irreversible' o 'clear').
        key_id (str, optional): ID della chiave AWS KMS utilizzata per la cifratura nel caso di anonimizzazione parziale.

    Returns:
        str: Il nome della cartella generato in base al tipo di anonimizzazione.
    """
    if anonymization_type == 'irreversible':
        # Genera un hash irreversibile del nome del paziente
        hashed_patient_name = hash_value(normalized_name)
        folder_name = hashed_patient_name[:16]
    elif anonymization_type == 'partial':
        if key_id is None:
            return None
        # Cifra il nome del paziente con AWS KMS
        encrypted_patient_name = encrypt_value_with_kms(normalized_name, key_id)
        if encrypted_patient_name is None:
            return None
        folder_name = encrypted_patient_name[:45]
    elif anonymization_type == 'clear':
        # Usa il nome normalizzato in chiaro
        folder_name = normalized_name
    else:
        return None
    
    return folder_name


def anonymize_dicom(dicom_file, patient_name, pseudonymized_id, key_id, anonymization_type):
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

    if anonymization_type == 'clear':
        return ds
    
    enable_encryption = 1  # Impostato a 1 per cifrare, a 0 per non cifrare

    def partial_anonymization(tag, value):
        if tag == 'PatientName' and value:
            # Cifra il nome del paziente utilizzando AWS KMS
            ds.PatientName = encrypt_value_with_kms(str(value), key_id)
        elif tag == 'PatientID' and value:
            # Pseudonimizza l'ID del paziente
            ds.PatientID = pseudonymized_id
        elif tag == 'PatientBirthDate' and value:
            # Formatta il campo delle data di nascita per impostarlo all'inizio dell'anno
            ds.PatientBirthDate = f"{value[:4]}0101"
            
            # Cifra la data di nascita
            encrypted_birth_date_hex = encrypt_value_with_kms(value, key_id)
            
            if encrypted_birth_date_hex is not None:
                # Converte il valore cifrato in formato esadeciamale in byte, poi in base64 per l'archiviazione
                encrypted_birth_date_bytes = bytes.fromhex(encrypted_birth_date_hex)
                encrypted_birth_date_base64 = base64.b64encode(encrypted_birth_date_bytes).decode('utf-8')
                
                # Aggiunge il valore cifrato al dataset DICOM
                ds.add_new((0x0011, 0x1010), 'LT', encrypted_birth_date_base64)
        elif tag in ['StudyDate', 'SeriesDate', 'AcquisitionDate', 'ContentDate', 'InstanceCreationDate'] and value:
            setattr(ds, tag, anonymize_date(value))
        elif tag in ['StudyTime', 'SeriesTime', 'AcquisitionTime', 'ContentTime'] and value:
                # Pseudonimizza l'orario per i tag relativi all'orario (Study, Series, Acquisition, Content)
            setattr(ds, tag, anonymize_time(value))
        elif tag == 'AccessionNumber' and value:
            # Cifra il numero di accesso utilizzando AWS KMS
            ds.AccessionNumber = encrypt_value_with_kms(value, key_id)
        elif tag == 'InstitutionName' and value:
            # Se la cifratura è abilitata, cifra il nome dell'istituzione usando AWS KMS
            if enable_encryption == 1:
                ds.InstitutionName = partially_encrypt_institution_name_with_kms(value, key_id)
            else:
                # Se la cifratura è disabilitata, lascia il nome dell'istituzione invariato
                ds.InstitutionName = value
        elif tag == 'InstanceCreationDate' and value:
            # Pseudonimizza la data di creazione dell'istanza
            ds.InstanceCreationDate = anonymize_date(value)
        elif tag == 'InstanceCreationTime' and value:
            # Pseudonimizza l'orario di creazione dell'istanza
            ds.InstanceCreationTime = anonymize_time(value)
        elif tag in ['InstitutionAddress', 'ReferringPhysicianName', 'OtherPatientIDs', 'IssuerOfPatientID',
                    'PatientAddress', 'DeviceSerialNumber', 'AdmissionID', 'StudyID', 'PatientComments',
                    'ImageComments'] and value:
            # Cifra i valori sensibili come indirizzo dell'istituzione, nome del medico riferente, ID del paziente, e altriimport csv
            setattr(ds, tag, encrypt_value_with_kms(str(value), key_id))
        elif tag in ['SOPInstanceUID', 'StudyInstanceUID', 'SeriesInstanceUID'] and value:
            # Cifra gli UID relativi a SOP, Study e Series utilizzando AWS KMS
            setattr(ds, tag, partially_encrypt_uid_with_kms(key_id, str(value)))
        elif tag == 'MediaStorageSOPInstanceUID' and value:
            # Cifra l'UID di MediaStorage SOPInstance utilizzando KMS
            ds.MediaStorageSOPInstanceUID = encrypt_value_with_kms(value, key_id)

    def irreversible_anonymization(tag, value):
        if tag == 'PatientName' and value:
            ds.PatientName = hash_value(patient_name)
        elif tag == 'PatientID' and value:
            ds.PatientID = pseudonymized_id
        elif tag == 'PatientBirthDate' and value:
            ds.PatientBirthDate = f"19900101"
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

    anonymize_referenced_sop_instance_uid(ds, key_id, anonymization_type)
    if 'MediaStorageSOPInstanceUID' in ds.file_meta:
        ds.file_meta.MediaStorageSOPInstanceUID = ds.SOPInstanceUID
    return ds

def decrypt_patient_name(encrypted_name_hex):
    """
    Decifra il nome del paziente, cifrato in formato esadecimale.

    Args:
        encrypted_name_hex (str): Nome del paziente cifrato in esadecimale.
        key (bytes): Chiave di decifratura.

    Returns:
        str: Nome del paziente decifrato.
    """
    return decrypt_person_name(encrypted_name_hex)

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

def decrypt_birth_date(encrypted_birth_date_base64):
    """
    Decifra la data di nascita del paziente, cifrata in base64.

    Args:
        encrypted_birth_date_base64 (str): Data di nascita del paziente cifrata in base64.
        key (bytes): Chiave di decifratura.

    Returns:
        str: Data di nascita del paziente decifrata.
    """
    return decrypt_base64_value(encrypted_birth_date_base64)

def decrypt_referring_physician_name(encrypted_rpn_hex):
    """
    Decifra il nome del medico referente, cifrato in formato esadecimale.

    Args:
        encrypted_rpn_hex (str): Nome del medico referente cifrato in esadecimale.
        key (bytes): Chiave di decifratura.

    Returns:
        str: Nome del medico referente decifrato.
    """
    return decrypt_person_name(encrypted_rpn_hex)

def decrypt_issuer_of_patient_id(encrypted_iopid_hex):
    """
    Decifra l'issuer dell'ID del paziente, cifrato in formato esadecimale,
    utilizzando AWS KMS per la decifrazione.

    Args:
        encrypted_iopid_hex (str): Issuer dell'ID del paziente cifrato in esadecimale.
        key_id (str): ID della chiave KMS da utilizzare per la decriptazione.

    Returns:
        str: Issuer dell'ID del paziente decifrato.
    """
    return decrypt_value_with_kms(encrypted_iopid_hex)

def decrypt_other_patient_ids(encrypted_opid_hex):
    """
    Decifra altri ID del paziente, cifrati in formato esadecimale.

    Args:
        encrypted_opid_hex (str): Altri ID del paziente cifrati in esadecimale.
        key (bytes): Chiave di decifratura.

    Returns:
        str: Altri ID del paziente decifrati.
    """
    return decrypt_value_with_kms(encrypted_opid_hex)

def decrypt_patient_address(encrypted_address_hex):
    """
    Decifra l'indirizzo del paziente, cifrato in formato esadecimale.

    Args:
        encrypted_address_hex (str): Indirizzo del paziente cifrato in esadecimale.
        key (bytes): Chiave di decifratura.

    Returns:
        str: Indirizzo del paziente decifrato.
    """
    return decrypt_value_with_kms(encrypted_address_hex)

def decrypt_patient_comments(encrypted_comments_hex):
    """
    Decifra i commenti associati al paziente, cifrati in formato esadecimale.

    Args:
        encrypted_comments_hex (str): Commenti cifrati in esadecimale.
        key (bytes): Chiave di decifratura.

    Returns:
        str: Commenti sul paziente decifrati.
    """
    return decrypt_value_with_kms(encrypted_comments_hex)

def decrypt_device_serial_number(encrypted_dsn_hex):
    """
    Decifra il numero seriale del dispositivo medico, cifrato in formato esadecimale.

    Args:
        encrypted_dsn_hex (str): Numero seriale del dispositivo cifrato in esadecimale.
        key (bytes): Chiave di decifratura.

    Returns:
        str: Numero seriale del dispositivo decifrato.
    """
    return decrypt_value_with_kms(encrypted_dsn_hex)

def decrypt_accession_number(encrypted_accession_hex):
    """
    Decifra il numero di accesso, cifrato in formato esadecimale.

    Args:
        encrypted_accession_hex (str): Numero di accesso cifrato in esadecimale.
        key (bytes): Chiave di decifratura.

    Returns:
        str: Numero di accesso decifrato.
    """
    return decrypt_value_with_kms(encrypted_accession_hex)

def decrypt_institution_name(encrypted_name_hex):
    """
    Decifra il nome dell'istituzione, cifrato in formato esadecimale.

    Args:
        encrypted_name_hex (str): Nome dell'istituzione cifrato in esadecimale.
        key (bytes): Chiave di decifratura.

    Returns:
        str: Nome dell'istituzione decifrato.
    """
    return decryption.decrypt_institution_name(encrypted_name_hex)

def decrypt_institution_address(encrypted_address_hex):
    """
    Decifra l'indirizzo dell'istituzione, cifrato in formato esadecimale.

    Args:
        encrypted_address_hex (str): Indirizzo dell'istituzione cifrato in esadecimale.
        key (bytes): Chiave di decifratura.

    Returns:
        str: Indirizzo dell'istituzione decifrato.
    """
    return decrypt_value_with_kms(encrypted_address_hex)

def decrypt_study_id(encrypted_study_id_hex):
    """
    Decifra l'ID dello studio, cifrato in formato esadecimale.

    Args:
        encrypted_study_id_hex (str): ID dello studio cifrato in esadecimale.
        key (bytes): Chiave di decifratura.

    Returns:
        str: ID dello studio decifrato.
    """
    return decrypt_value_with_kms(encrypted_study_id_hex)

def decrypt_image_comments(encrypted_image_comments_hex):
    """
    Decifra i commenti sull'immagine, cifrati in formato esadecimale.

    Args:
        encrypted_image_comments_hex (str): Commenti sull'immagine cifrati in esadecimale.
        key (bytes): Chiave di decifratura.

    Returns:
        str: Commenti sull'immagine decifrati.
    """
    return decrypt_value_with_kms(encrypted_image_comments_hex)

def decrypt_admission_id(encrypted_admission_id_hex):
    """
    Decifra l'ID di ammissione, cifrato in formato esadecimale.

    Args:
        encrypted_admission_id_hex (str): ID di ammissione cifrato in esadecimale.
        key (bytes): Chiave di decifratura.

    Returns:
        str: ID di ammissione decifrato.
    """
    return decrypt_value_with_kms(encrypted_admission_id_hex)

def decrypt_sop_instance_uid(encrypted_uid_hex):
    """
    Decifra parzialmente l'UID dell'istanza SOP, cifrato in formato esadecimale.

    Args:
        encrypted_uid_hex (str): UID dell'istanza SOP cifrato in esadecimale.
        key (bytes): Chiave di decifratura.

    Returns:
        str: UID dell'istanza SOP parzialmente decifrato.
    """
    return partially_decrypt_uid(encrypted_uid_hex)

def decrypt_media_storage_sop_instance_uid(encrypted_uid_hex):
    """
    Decifra parzialmente l'UID di storage media dell'istanza SOP, cifrato in formato esadecimale.

    Args:
        encrypted_uid_hex (str): UID di storage media dell'istanza SOP cifrato in esadecimale.
        key (bytes): Chiave di decifratura.

    Returns:
        str: UID di storage media dell'istanza SOP parzialmente decifrato.
    """
    return partially_decrypt_uid(encrypted_uid_hex)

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

def decrypt_study_instance_uid(encrypted_uid_hex):
    """
    Decifra parzialmente l'UID dello studio DICOM, cifrato in formato esadecimale.

    Args:
        encrypted_uid_hex (str): UID dello studio DICOM cifrato in esadecimale.
        key (bytes): Chiave di decifratura.

    Returns:
        str: UID dello studio DICOM parzialmente decifrato.
    """
    return partially_decrypt_uid(encrypted_uid_hex)

def decrypt_series_instance_uid(encrypted_uid_hex):
    """
    Decifra parzialmente l'UID della serie DICOM, cifrato in formato esadecimale.

    Args:
        encrypted_uid_hex (str): UID della serie DICOM cifrato in esadecimale.
        key (bytes): Chiave di decifratura.

    Returns:
        str: UID della serie DICOM parzialmente decifrato.
    """
    return partially_decrypt_uid(encrypted_uid_hex)

def process_patient(patient_name, original_id, studies_url, series_url, instances_url, pseudonymized_id, key_id, anonymization_type, general_folder, patient_id_mapping):
    """
    Elabora i dati di un paziente, gestendo la creazione della cartella del paziente e il recupero e l'elaborazione dei suoi studi DICOM.

    Args:
        patient_name (str): Il nome del paziente.
        original_id (str): L'ID originale del paziente usato per recuperare i suoi studi DICOM.
        studies_url (str): URL da cui recuperare gli studi DICOM associati a un paziente.
        series_url (str): URL da cui recuperare le istanze della serie.
        instances_url (str): URL da cui recuperare le istanze della serie.
        pseudonymized_id (str): ID pseudonimizzato del paziente.
        key_id (str): ID della chiave di cifratura.
        anonymization_type (str): Tipo di anonimizzazione da applicare ('partial', 'irreversible' o 'clear').
        general_folder (str): La cartella generale in cui verranno create le cartelle dei pazienti.
        patient_id_mapping (dict): Mappa degli ID pseudonimizzati agli ID originali del paziente.

    Returns:
        None
    """
    # Genera il nome della cartella del paziente
    patient_folder_name = generate_patient_folder_name(patient_name, anonymization_type, key_id)

    if not patient_folder_name:
        return

    # Definisce il percorso della cartella del paziente
    patient_folder = os.path.join(general_folder, patient_folder_name)

    # Verifica se la cartella esiste già e aggiungi un suffisso numerico solo se l'anonimizzazione è 'partial'
    if anonymization_type == 'partial':  # Solo per anonimizzazione 'partial'
        original_patient_folder = patient_folder
        counter = 1
        while os.path.exists(patient_folder):
            patient_folder = f"{original_patient_folder}_{counter}"
            counter += 1

    # Crea la cartella del paziente
    os.makedirs(patient_folder, exist_ok=True)
    if not os.path.exists(patient_folder):
        return

    # Usa l'ID originale per cercare gli studi sul server
    try:
        studies = get_studies(original_id, studies_url)
    except Exception as e:
        return

    # Elabora ogni studio
    for study in studies:
        process_study(study, patient_folder, series_url, instances_url, patient_name, pseudonymized_id, key_id, anonymization_type, patient_id_mapping)



def process_series(series, study_uid, study_folder, instances_url, patient_name, pseudonymized_id, key_id, anonymization_type, patient_id_mapping):
    """
    Processa una serie DICOM in base al tipo di anonimizzazione, salvando ciascuna serie in una cartella specifica.

    Args:
        series (dict): Dizionario contenente i dati della serie DICOM, incluso l'UID della serie.
        study_uid (str): L'UID dello studio DICOM associato alla serie.
        study_folder (str): Percorso della cartella di destinazione per lo studio DICOM.
        instances_url (str): URL da cui recuperare le istanze della serie.
        patient_name (str): Il nome del paziente associato alla serie.
        pseudonymized_id (str): ID pseudonimizzato del paziente.
        key_id (str): ID della chiave KMS per la cifratura parziale dell'UID relativo alla serie.
        anonymization_type (str): Tipo di anonimizzazione da applicare ('partial', 'irreversible' o 'clear').
        patient_id_mapping (dict): Mappa degli ID pseudonimizzati agli ID originali del paziente.

    Returns:
        None
    """
    series_uid = series['0020000E']['Value'][0]
    
    # Determina il nome della cartella della serie in base al tipo di anonimizzazione
    if anonymization_type == 'partial':
        encrypted_series_uid = partially_encrypt_uid_with_kms(key_id, series_uid)
        series_folder_name = encrypted_series_uid[:45]
    elif anonymization_type == 'irreversible':
        hashed_series_uid = hash_value(series_uid)
        series_folder_name = hashed_series_uid[:30]
    elif anonymization_type == 'clear':
        series_folder_name = series_uid
    else:
        return

    # Definisce il percorso della cartella della serie
    series_folder = os.path.join(study_folder, series_folder_name)

    # Aggiungi suffisso numerico solo se l'anonimizzazione è 'partial'
    if anonymization_type == 'partial':  # Solo quando 'partial'
        original_series_folder = series_folder
        counter = 1
        while os.path.exists(series_folder):
            series_folder = f"{original_series_folder}_{counter}"
            counter += 1

    # Crea la cartella della serie
    os.makedirs(series_folder, exist_ok=True)

    try:
        instances = get_instances(study_uid, series_uid, instances_url)
    except Exception as e:
        return

    # Processa ciascuna istanza
    for instance in instances:
        process_instance(instance, study_uid, series_uid, series_folder, patient_name, pseudonymized_id, key_id, anonymization_type, patient_id_mapping)


def process_instance(instance, study_uid, series_uid, series_folder, patient_name, pseudonymized_id, key_id, anonymization_type, patient_id_mapping):
    """
    Scarica e anonimizza un'istanza DICOM in base al tipo di anonimizzazione specificato, utilizzando AWS KMS per la decriptazione.

    Args:
        instance (dict): Dizionario contenente i dati dell'istanza DICOM.
        study_uid (str): UID dello studio DICOM associato all'istanza.
        series_uid (str): UID della serie DICOM che contiene l'istanza.
        series_folder (str): Percorso della cartella di destinazione dove salvare l'istanza.
        patient_name (str): Nome del paziente associato all'istanza.
        pseudonymized_id (str): ID pseudonimizzato del paziente.
        key_id (str): ID della chiave AWS KMS da utilizzare per la decriptazione.
        anonymization_type (str): Tipo di anonimizzazione da applicare ('partial', 'irreversible', 'clear').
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
    elif anonymization_type == 'partial':
        encrypted_instance_uid = partially_encrypt_uid_with_kms(key_id, sop_instance_uid)
        instance_file_name = f"{encrypted_instance_uid[:45]}.dcm"
    else:
        return

    output_path = os.path.join(series_folder, instance_file_name)

    # Verifica se il file esiste già e aggiungi un suffisso numerico solo se l'anonimizzazione è 'partial'
    if anonymization_type == 'partial':  # Solo quando l'anonimizzazione è 'partial'
        original_output_path = output_path
        counter = 1
        while os.path.exists(output_path):
            output_path = f"{os.path.splitext(original_output_path)[0]}_{counter}.dcm"
            counter += 1

    temp_path = os.path.join(series_folder, f"temp_{instance_file_name}")

    # Scarica l'istanza e applica l'anonimizzazione
    try:
        if anonymization_type == 'clear':
            download_instance(study_uid, series_uid, sop_instance_uid, output_path)
            return

        download_instance(study_uid, series_uid, sop_instance_uid, temp_path)
        
        # Applica l'anonimizzazione
        anonymized_ds = anonymize_dicom(temp_path, patient_name, pseudonymized_id, key_id, anonymization_type)
        anonymized_ds.save_as(output_path)

        # Decifratura dei campi se il tipo di anonimizzazione è 'partial'
        if anonymization_type == 'partial':
            decrypted_values = decrypt_fields(anonymized_ds, patient_id_mapping)

            # Decifra il campo 'PatientBirthDate' se presente e crittografato
            if 'PatientBirthDate' in anonymized_ds and anonymized_ds.get((0x0011, 0x1010)):
                anonymized_ds.PatientBirthDate = decrypt_birth_date(anonymized_ds[(0x0011, 0x1010)].value)
            
            # Decifra il campo 'MediaStorageSOPInstanceUID' se presente e crittografato
            if 'MediaStorageSOPInstanceUID' in anonymized_ds.file_meta and anonymized_ds.file_meta.MediaStorageSOPInstanceUID:
                decrypted_media_sop_uid = partially_decrypt_uid(anonymized_ds.file_meta.MediaStorageSOPInstanceUID)
                if decrypted_media_sop_uid:
                    anonymized_ds.file_meta.MediaStorageSOPInstanceUID = decrypted_media_sop_uid
            
            # Aggiorna i campi decifrati nel dataset DICOM
            for field, decrypted_value in decrypted_values.items():
                if decrypted_value:
                    setattr(anonymized_ds, field, decrypted_value)

            # Salva la versione decifrata per riferimento
            decrypted_output_path = os.path.join(series_folder, f"decrypted_{instance_file_name}")

            # Verifica se il file decrittografato esiste già e aggiunge un suffisso numerico solo per 'partial'
            if anonymization_type == 'partial':
                original_decrypted_output_path = decrypted_output_path
                counter = 1
                while os.path.exists(decrypted_output_path):
                    decrypted_output_path = f"{os.path.splitext(original_decrypted_output_path)[0]}_{counter}.dcm"
                    counter += 1
            try:
                anonymized_ds.save_as(decrypted_output_path)
            except Exception as e:
                pass

        
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)

def process_study(study, patient_folder, series_url, instances_url, patient_name, pseudonymized_id, key_id, anonymization_type, patient_id_mapping):
    """
    Elabora uno studio DICOM e gestisce la creazione di cartelle per le serie, basandosi sul tipo di anonimizzazione specificato.

    Args:
        study (dict): Dizionario contenente i dati dello studio DICOM.
        patient_folder (str): Percorso della cartella del paziente.
        series_url (str): URL da cui recuperare le serie dello studio.
        instances_url (str): URL da cui recuperare le istanze delle serie.
        patient_name (str): Nome del paziente associato allo studio.
        pseudonymized_id (str): ID pseudonimizzato del paziente.
        key_id (str): ID della chiave KMS per la cifratura parziale dell'UID dello studio.
        anonymization_type (str): Tipo di anonimizzazione ('partial', 'irreversible', 'clear').
        patient_id_mapping (dict): Mappa degli ID pseudonimizzati agli ID originali del paziente.

    Returns:
        None
    """
    study_uid = study['0020000D']['Value'][0]  # Estrae l'UID dello studio

    # Determina il nome della cartella dello studio
    if anonymization_type == 'partial':
        encrypted_study_uid = partially_encrypt_uid_with_kms(key_id, study_uid)
        study_folder_name = encrypted_study_uid[:45]
    elif anonymization_type == 'irreversible':
        hashed_study_uid = hash_value(study_uid)
        study_folder_name = hashed_study_uid[:45]  # Limita la lunghezza del nome
    elif anonymization_type == 'clear':
        study_folder_name = study_uid
    else:
        return

    # Definisce il percorso della cartella dello studio
    study_folder = os.path.join(patient_folder, study_folder_name)

    # Verifica se la cartella esiste già, e se sì, aggiunge un suffisso numerico solo se l'anonimizzazione è 'partial'
    if anonymization_type == 'partial':  # Aggiunge suffissi solo se l'anonimizzazione è 'partial'
        counter = 1
        original_study_folder = study_folder  # Salva il nome originale per usarlo nel caso di duplicati
        while os.path.exists(study_folder):
            study_folder = f"{original_study_folder}_{counter}"
            counter += 1

    # Crea la cartella dello studio assicurandosi che il nome sia univoco
    os.makedirs(study_folder, exist_ok=True)

    try:
        # Recupera l'elenco delle serie associate allo studio
        series_list = get_series(study_uid, series_url)
    except Exception as e:
        return

    # Elabora ciascuna serie
    for series in series_list:
        process_series(series, study_uid, study_folder, instances_url, patient_name, pseudonymized_id, key_id, anonymization_type, patient_id_mapping)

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
        
        try:
            patient_id = get_patient_id(patient_name, patients_url)
            if patient_id:
                found_patients.append(formatted_name)
                patient_data[formatted_name] = patient_id
            else:
                not_found_patients.append(formatted_name)
        except Exception as e:
            pass

    if anonymization_type != 'clear':
        # Genera la mappa di pseudonimi e la mappatura in memoria
        pseudonym_map, patient_id_mapping = generate_pseudonymized_ids(found_patients, patient_data)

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

        key_id = settings.AWS_KMS_KEY_ID if anonymization_type != 'clear' else None
        process_patient(
            patient_name,
            patient_id,  # Usa l'ID originale per il server
            studies_url,
            series_url,
            instances_url,
            pseudonymized_id,  # Usa ID pseudonimizzato per i file locali se non 'clear'
            key_id,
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
