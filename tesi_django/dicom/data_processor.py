import logging
from django.conf import settings
import csv
import os
import pydicom
import base64

from tesi_django.dicom.dicom_handler import download_instance
from tesi_django.dicom.helpers import format_patient_name
from tesi_django.dicom.network_utils import get_instances, get_patient_id, get_series, get_studies
from tesi_django.utils import decryption
from tesi_django.utils.decryption import decrypt_base64_value, decrypt_fields, decrypt_person_name, decrypt_value, decrypt_with_offset, partially_decrypt_uid
from tesi_django.utils.crypto_utils import anonymize_date, anonymize_referenced_sop_instance_uid, anonymize_time, encrypt_value, hash_value, partially_encrypt_institution_name, partially_encrypt_uid, save_new_key

# Configurazione del logging usando i parametri di settings
logging.basicConfig(
    filename=settings.DICOM_LOG_FILE,
    level=getattr(logging, settings.DICOM_LOG_LEVEL),
    format='%(asctime)s - %(levelname)s - %(message)s'
)

# Funzione per generare il nome della cartella del paziente
def generate_patient_folder_name(normalized_name, anonymization_type, key):
    if anonymization_type == 'irreversible':
        hashed_patient_name = hash_value(normalized_name)
        return hashed_patient_name[:16]
    elif anonymization_type == 'partial':
        encrypted_patient_name = encrypt_value(key, normalized_name)
        encrypted_patient_name_hex = encrypted_patient_name.hex()
        return encrypted_patient_name_hex[:24]
    elif anonymization_type == 'clear':
        return normalized_name
    else:
        logging.error(f"Unknown anonymization type: {anonymization_type}")
        return None

def anonymize_dicom(dicom_file, patient_name, patient_id, key, anonymization_type):
    ds = pydicom.dcmread(dicom_file)  # Legge il file DICOM
    sensitive_tags = settings.SENSITIVE_DICOM_TAGS  # Elenco dei tag sensibili da anonimizzare o cifrare

    if anonymization_type == 'clear':
        return ds

    def partial_anonymization(tag, value):
        """Funzione per anonimizzare parzialmente un tag DICOM."""
        if tag == 'PatientName' and value:
            ds.PatientName = encrypt_value(key, str(value)).hex()
        elif tag == 'PatientID' and value:
            ds.PatientID = encrypt_value(key, patient_id).hex()
        elif tag == 'PatientBirthDate' and value:
            ds.PatientBirthDate = f"{value[:4]}0101"  # Mantenere solo l'anno
            encrypted_birth_date = encrypt_value(key, value)
            ds.add_new((0x0011, 0x1010), 'LT', base64.b64encode(encrypted_birth_date).decode('utf-8'))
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
        """Funzione per anonimizzare irreversibilmente un tag DICOM."""
        if tag == 'PatientName' and value:
            ds.PatientName = hash_value(patient_name)
        elif tag == 'PatientID' and value:
            ds.PatientID = hash_value(patient_id)
        elif tag == 'PatientBirthDate' and value:
            ds.PatientBirthDate = f"{value[:4]}0101"  # Mantenere solo l'anno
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

    # Eseguiamo l'anonimizzazione su ciascun tag sensibile
    for tag in sensitive_tags:
        value = getattr(ds, tag, None)
        if value:
            if anonymization_type == 'partial':
                partial_anonymization(tag, value)
            elif anonymization_type == 'irreversible':
                irreversible_anonymization(tag, value)

    # Chiamata alla funzione principale di anonimizzazione per i Referenced SOP Instance UID
    anonymize_referenced_sop_instance_uid(ds, key, anonymization_type)


    # Aggiornamento MediaStorageSOPInstanceUID nel file metadata
    if 'MediaStorageSOPInstanceUID' in ds.file_meta:
        ds.file_meta.MediaStorageSOPInstanceUID = ds.SOPInstanceUID

    return ds  # Ritorna il dataset DICOM modificato

def decrypt_patient_name(encrypted_name_hex, key):
    return decrypt_person_name(encrypted_name_hex, key)

def decrypt_patient_id(encrypted_id_hex, key):
    return decrypt_value(encrypted_id_hex, key)

def decrypt_birth_date(encrypted_birth_date_base64, key):
    return decrypt_base64_value(encrypted_birth_date_base64, key)

def decrypt_referring_physician_name(encrypted_rpn_hex, key):
    return decrypt_person_name(encrypted_rpn_hex, key)

def decrypt_issuer_of_patient_id(encrypted_iopid_hex, key):
    return decrypt_value(encrypted_iopid_hex, key)

def decrypt_other_patient_ids(encrypted_opid_hex, key):
    return decrypt_value (encrypted_opid_hex, key)

def decrypt_patient_address(encrypted_address_hex, key):
    return decrypt_value(encrypted_address_hex, key)

def decrypt_patient_comments(encrypted_comments_hex, key):
    return decrypt_value(encrypted_comments_hex, key)

def decrypt_device_serial_number(encrypted_dsn_hex, key):
    return decrypt_value(encrypted_dsn_hex, key)

def decrypt_accession_number(encrypted_accession_hex, key):
    return decrypt_value(encrypted_accession_hex, key)

def decrypt_institution_name(encrypted_name_hex, key):
    return decryption.decrypt_institution_name(encrypted_name_hex, key)

def decrypt_institution_address(encrypted_address_hex, key):
    return decrypt_value(encrypted_address_hex, key)

def decrypt_study_id(encrypted_study_id_hex, key):
    return decrypt_value(encrypted_study_id_hex, key)

def decrypt_image_comments(encrypted_image_comments_hex, key):
    return decrypt_value(encrypted_image_comments_hex, key)

def decrypt_admission_id(encrypted_admission_id_hex, key):
    return decrypt_value(encrypted_admission_id_hex, key)

def decrypt_sop_instance_uid(encrypted_uid_hex, key):
    return partially_decrypt_uid(encrypted_uid_hex, key)

def decrypt_media_storage_sop_instance_uid(encrypted_uid_hex, key):
    return partially_decrypt_uid(encrypted_uid_hex, key)

def decrypt_date(camouflaged_date, offset_days):
    return decrypt_with_offset(camouflaged_date, offset_days, "date")

def decrypt_time(camouflaged_time, offset_minutes):
    return decrypt_with_offset(camouflaged_time, offset_minutes, "time")

def decrypt_study_instance_uid(encrypted_uid_hex, key):
    return partially_decrypt_uid(encrypted_uid_hex, key)

def decrypt_series_instance_uid(encrypted_uid_hex, key):
    return partially_decrypt_uid(encrypted_uid_hex, key)
    
# Funzione per elaborare un'istanza
def process_instance(instance, study_uid, series_uid, series_folder, patient_name, patient_id, key, anonymization_type):
    sop_instance_uid = instance['00080018']['Value'][0]  # Estrae l'UID dell'istanza

    if anonymization_type == 'clear':
        instance_file_name = f"{sop_instance_uid}.dcm"
    # Applica la logica solo se l'anonimizzazione è 'irreversible'
    elif anonymization_type == 'irreversible':
        if len(sop_instance_uid) > 30:
            clear_part = sop_instance_uid[:30]
            hashed_part = hash_value(sop_instance_uid[30:])
            instance_file_name = f"{clear_part}{hashed_part[:10]}.dcm"  # Usa solo 10 caratteri dell'hash per contenere il nome
        else:
            # Se l'UID è più corto di 30 caratteri, hash tutto
            instance_file_name = f"{hash_value(sop_instance_uid)[:30]}.dcm"
    else:
        # Per anonimizzazione 'partial', cifra parzialmente come previsto
        encrypted_instance_uid = partially_encrypt_uid(key, sop_instance_uid)
        instance_file_name = f"{encrypted_instance_uid[:30]}.dcm"  # Limita la lunghezza per anonimizzazione parziale

    output_path = os.path.join(series_folder, instance_file_name)

    if anonymization_type == 'clear':
        download_instance(study_uid, series_uid, sop_instance_uid, output_path)
        logging.info(f'Downloaded DICOM instance {sop_instance_uid} in clear mode to {output_path}')
        return
        
    # Scarica e anonimizza l'istanza DICOM
    temp_path = os.path.join(series_folder, f"temp_{instance_file_name}")
    download_instance(study_uid, series_uid, sop_instance_uid, temp_path)
    anonymized_ds = anonymize_dicom(temp_path, patient_name, patient_id, key, anonymization_type)
    anonymized_ds.save_as(output_path)
    logging.info(f"Downloaded and anonymized instance {sop_instance_uid} to {output_path}")

    # Decifratura dei campi se il tipo di anonimizzazione è parziale
    if anonymization_type == 'partial':
        decrypted_values = decrypt_fields(anonymized_ds, key)

        if 'PatientBirthDate' in anonymized_ds and anonymized_ds[(0x0011, 0x1010)].value:
            anonymized_ds.PatientBirthDate = decrypt_birth_date(anonymized_ds[(0x0011, 0x1010)].value, key)
        
        if 'MediaStorageSOPInstanceUID' in anonymized_ds.file_meta and anonymized_ds.file_meta.MediaStorageSOPInstanceUID:
            decrypted_media_sop_uid = decrypt_media_storage_sop_instance_uid(anonymized_ds.file_meta.MediaStorageSOPInstanceUID, key)
            if decrypted_media_sop_uid:
                anonymized_ds.file_meta.MediaStorageSOPInstanceUID = decrypted_media_sop_uid
        
        # Aggiorna i campi nel dataset DICOM
        for field, decrypted_value in decrypted_values.items():
            if decrypted_value:
                setattr(anonymized_ds, field, decrypted_value)

        decrypted_output_path = os.path.join(series_folder, f"decrypted_{instance_file_name}")
        try:
            anonymized_ds.save_as(decrypted_output_path)
            logging.info(f"Saved decrypted DICOM file to {decrypted_output_path}")
        except Exception as e:
            logging.error(f"Failed to save decrypted DICOM file: {e}")

    os.remove(temp_path)

# Funzione per elaborare una serie di immagini
def process_series(series, study_uid, study_folder, instances_url, patient_name, patient_id, key, anonymization_type):
    series_uid = series['0020000E']['Value'][0]  # Estrae l'UID della serie
    
    # Applica la cifratura parziale se il tipo di anonimizzazione è 'partial'
    if anonymization_type == 'partial':
        encrypted_series_uid = partially_encrypt_uid(key, series_uid)
        # Limita la lunghezza del nome della cartella a 30 caratteri
        series_folder_name = encrypted_series_uid[:30]
    elif anonymization_type == 'irreversible':
        hashed_series_uid = hash_value(series_uid)  # Limita la lunghezza a 30 caratteri anche per l'anonimizzazione irreversibile
        series_folder_name  = hashed_series_uid[:30]
    elif anonymization_type == 'clear':
        series_folder_name = series_uid
    else:
        logging.error(f"Unknown anonymization type: {anonymization_type}")
        return

    # Definisce il percorso della cartella della serie
    series_folder = os.path.join(study_folder, series_folder_name)
    os.makedirs(series_folder, exist_ok=True)  # Crea la cartella se non esiste
    
    instances = get_instances(study_uid, series_uid, instances_url)
    logging.info(f"Found {len(instances)} instances in Series {series_uid}.")
    
    for instance in instances:
        process_instance(instance, study_uid, series_uid, series_folder, patient_name, patient_id, key, anonymization_type)

# Funzione per processare uno studio
def process_study(study, patient_folder, series_url, instances_url, patient_name, patient_id, key, anonymization_type):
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
        process_series(series, study_uid, study_folder, instances_url, patient_name, patient_id, key, anonymization_type)

# Funzione per processare un paziente
def process_patient(patient_name, patient_id, studies_url, series_url, instances_url, key, anonymization_type, general_folder):
    patient_folder_name = generate_patient_folder_name(patient_name, anonymization_type, key)
    if not patient_folder_name:
        logging.error("Error generating patient folder name.")
        return
    logging.info(f"Processing patient ID {patient_id} with folder name {patient_folder_name}")
    patient_folder = os.path.join(general_folder, patient_folder_name)
    os.makedirs(patient_folder, exist_ok=True)
    if not os.path.exists(patient_folder):
        logging.error(f"Error: Unable to create folder {patient_folder}")
        return
    studies = get_studies(patient_id, studies_url)
    logging.info(f"Found {len(studies)} studies for Patient ID {patient_id}.")
    for study in studies:
        process_study(study, patient_folder, series_url, instances_url, patient_name, patient_id, key, anonymization_type)

# Funzione per elaborare la lista dei pazienti da un file CSV
def process_patient_list(csv_file, patients_url, studies_url, series_url, instances_url, anonymization_type):
    logging.info("Processing uploaded CSV file.")
    
    # Percorso principale di salvataggio per i file DICOM
    dicom_save_path = os.path.join(settings.MEDIA_ROOT, 'dicom_files')
    os.makedirs(dicom_save_path, exist_ok=True)
    absolute_dicom_save_path = os.path.abspath(dicom_save_path)
    
    # Decodifica il file CSV e legge le righe
    decoded_file = csv_file.read().decode('utf-8').splitlines()
    reader = csv.reader(decoded_file)
    next(reader, None)  # Salta l'intestazione
    
    found_patients = []      # Lista per i pazienti trovati
    not_found_patients = []   # Lista per i pazienti non trovati

    for row in reader:
        patient_name = row[0].strip()  # Legge e pulisce il nome del paziente
        formatted_name = format_patient_name(patient_name)  # Formatta il nome del paziente
        
        # Cerca l'ID del paziente
        patient_id = get_patient_id(patient_name, patients_url)
        
        if patient_id:
            # Paziente trovato: aggiungi alla lista dei trovati e processa
            found_patients.append(formatted_name)
            logging.info(f"Patient '{formatted_name}' found with ID '{patient_id}'. Processing data.")
            
            # Salva una nuova chiave di cifratura e processa il paziente
            key = save_new_key()
            process_patient(formatted_name, patient_id, studies_url, series_url, instances_url, key,
                            anonymization_type, absolute_dicom_save_path)
        else:
            # Paziente non trovato: aggiungi alla lista dei non trovati
            logging.warning(f"Patient '{formatted_name}' not found in the system.")
            not_found_patients.append(formatted_name)

    # Restituisci le liste dei pazienti trovati e non trovati, insieme al percorso di salvataggio
    return {
        "found_patients": found_patients,
        "not_found_patients": not_found_patients,
        "dicom_save_path": absolute_dicom_save_path
    }

