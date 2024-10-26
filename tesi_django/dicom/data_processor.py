from datetime import datetime, timedelta
import logging
from django.conf import settings
import csv
import os
import pydicom
import base64

from tesi_django.dicom.dicom_handler import download_instance
from tesi_django.dicom.network_utils import format_patient_name, get_instances, get_patient_id, get_series, get_studies
from tesi_django.utils.decryption import decrypt_base64_value, decrypt_fields, decrypt_person_name, decrypt_value, decrypt_with_offset, partially_decrypt_uid
from tesi_django.utils.crypto_utils import anonymize_date, anonymize_time, encrypt_value, hash_value, partially_encrypt_institution_name, partially_encrypt_uid, save_new_key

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
    else:
        logging.error(f"Unknown anonymization type: {anonymization_type}")
        return None

# Funzione per anonimizzare e cifrare i dati DICOM
def anonymize_dicom(dicom_file, patient_name, patient_id, key, anonymization_type):
    ds = pydicom.dcmread(dicom_file) # Legge il file DICOM
    # Elenco dei tag sensibili da anonimizzare o cifrare
    sensitive_tags = sensitive_tags = settings.SENSITIVE_DICOM_TAGS

    # Ciclo per anonimizzare o cifrare i tag sensibili
    for tag in sensitive_tags:
        if tag in ds:
            value = getattr(ds, tag, None)
            # Anonimizzazione parziale tramite cifratura (AES-CBC)
            if anonymization_type == 'partial':
                # Se il tag è il nome del paziente
                if tag == 'PatientName':
                    if value:
                        encrypted_name = encrypt_value(key, str(value))
                        ds.PatientName = encrypted_name.hex()
                    else:
                        ds.PatientName = ''
                # Analogamente per gli altri tag, cifra o anonimizza a seconda del valore
                # Se è necessario mantenere la compatibilità con gli standard DICOM,
                # i valori cifrati vengono convertiti in esadecimale o base64 prima di essere salvati
                # Ulteriori controlli e conversioni sono effettuati per ogni tag sensibile
                elif tag == 'PatientID':
                    if value:
                        encrypted_id = encrypt_value(key, patient_id)
                        ds.PatientID = encrypted_id.hex()
                    else:
                        ds.PatientID = ''
                elif tag == 'PatientBirthDate':
                    birth_date = value
                    if birth_date:
                        year = birth_date[:4]
                        ds.PatientBirthDate = f"{year}0101"
                        encrypted_birth_date = encrypt_value(key, birth_date)
                        encrypted_birth_date_base64 = base64.b64encode(encrypted_birth_date).decode('utf-8')
                        ds.add_new((0x0011, 0x1010), 'LT', encrypted_birth_date_base64)
                    else:
                        ds.PatientBirthDate = ''
                elif tag in ['StudyDate', 'SeriesDate', 'AcquisitionDate', 'ContentDate']:
                    if value:
                        setattr(ds, tag, anonymize_date(value))
                    else:
                        setattr(ds, tag, '')
                elif tag in ['StudyTime', 'SeriesTime', 'AcquisitionTime', 'ContentTime']:
                    if value:
                        setattr(ds, tag, anonymize_time(value))
                    else:
                        setattr(ds, tag, '')
                elif tag == 'AccessionNumber':
                    if value:
                        encrypted_an = encrypt_value(key, value)
                        ds.AccessionNumber = encrypted_an.hex()
                    else:
                        ds.AccessionNumber = ''
                elif tag == 'InstitutionName' and value:
                        ds.InstitutionName = partially_encrypt_institution_name(value, key)
                elif tag == 'InstitutionAddress':
                    if value:
                        encrypted_ia = encrypt_value(key, value)
                        ds.InstitutionAddress = encrypted_ia.hex()
                    else:
                        ds.InstitutionAddress = ''
                elif tag == 'ReferringPhysicianName':
                    if value:
                        encrypted_rpn = encrypt_value(key, str(value))
                        ds.ReferringPhysicianName = encrypted_rpn.hex()
                    else:
                        ds.ReferringPhysicianName = ''
                elif tag == 'IssuerOfPatientID':
                    if value:
                        encrypted_iopid = encrypt_value(key, str(value))
                        ds.IssuerOfPatientID = encrypted_iopid.hex()
                    else:
                        ds.IssuerOfPatientID = ''
                elif tag == 'OtherPatientIDs':
                    if value:
                        encrypted_opid = encrypt_value(key, str(value))
                        ds.OtherPatientIDs = encrypted_opid.hex()
                    else:
                        ds.OtherPatientIDs = ''
                elif tag == 'PatientAddress':
                    if value:
                        encrypted_address = encrypt_value(key, value)
                        ds.PatientAddress = encrypted_address.hex()
                    else:
                        ds.PatientAddress = ''
                elif tag == 'PatientComments':
                    if value:
                        encrypted_comments = encrypt_value(key, value)
                        ds.PatientComments = encrypted_comments.hex()
                    else:
                        ds.PatientComments = ''
                elif tag == 'DeviceSerialNumber':
                    if value:
                        encrypted_dsn = encrypt_value(key, value)
                        ds.DeviceSerialNumber = encrypted_dsn.hex()
                    else:
                        ds.DeviceSerialNumber = ''
                elif tag == 'StudyID':
                    if value:
                        encrypted_study_id = encrypt_value(key, value)
                        ds.StudyID = encrypted_study_id.hex()
                    else:
                        ds.StudyID = ''
                elif tag == 'ImageComments':
                    if value:
                        encrypted_image_comments = encrypt_value(key, value)
                        ds.ImageComments = encrypted_image_comments.hex()
                    else:
                        ds.ImageComments = ''
                elif tag == 'AdmissionID':
                    if value:
                        encrypted_admission_id = encrypt_value(key, value)
                        ds.AdmissionID = encrypted_admission_id.hex()
                    else:
                        ds.AdmissionID = ''
                elif tag == 'SOPInstanceUID' and value:
                    ds.SOPInstanceUID = partially_encrypt_uid(key, str(value))
                elif tag == 'StudyInstanceUID' and value:
                        ds.StudyInstanceUID = partially_encrypt_uid(key, str(value))
                elif tag == 'SeriesInstanceUID' and value:
                        ds.SeriesInstanceUID = partially_encrypt_uid(key, str(value))
                elif tag == 'MediaStorageSOPInstanceUID':
                    new_media = encrypt_value(key, value)
                    ds.MediaStorageSOPInstanceUID = new_media.hex()
                    pass
                else:
                    del ds[tag]
            # Anonimizzazione irreversibile tramite hashing
            elif anonymization_type == 'irreversible':
                if tag == 'PatientName':
                    if value:
                        ds.PatientName = hash_value(patient_name)
                    else:
                        ds.PatientName = ''
                # Analogamente per gli altri tag, hasha il valore
                # Se il valore è vuoto, imposta il campo corrispondente a una stringa vuota
                elif tag == 'PatientID':
                    if value:
                        ds.PatientID = hash_value(patient_id)
                    else:
                        ds.PatientID = ''
                elif tag == 'PatientBirthDate':
                    if value:
                        original_birthdate = value
                        year = original_birthdate[:4]
                        ds.PatientBirthDate = f"{year}0101"
                    else:
                        ds.PatientBirthDate = ''
                elif tag == 'ReferringPhysicianName':
                    if value:
                        ds.ReferringPhysicianName = hash_value(str(value))
                    else:
                        ds.ReferringPhysicianName = ''
                elif tag == 'IssuerOfPatientID':
                    if value:
                        ds.IssuerOfPatientID = hash_value(str(value))
                    else:
                        ds.IssuerOfPatientID = ''
                elif tag == 'OtherPatientIDs':
                    if value:
                        ds.OtherPatientIDs = hash_value(str(value))
                    else:
                        ds.OtherPatientIDs = ''
                elif tag == 'PatientAddress':
                    if value:
                        ds.PatientAddress = hash_value(value)
                    else:
                        ds.PatientAddress = ''
                elif tag == 'PatientComments':
                    ds.PatientComments = ''
                elif tag == 'DeviceSerialNumber':
                    if value:
                        ds.DeviceSerialNumber = hash_value(value)
                    else:
                        ds.DeviceSerialNumber = ''
                elif tag == 'StudyID':
                    if value:
                        ds.StudyID = hash_value(value)
                    else:
                        ds.StudyID = ''
                elif tag == 'ImageComments':
                    ds.ImageComments = ''
                elif tag == 'AdmissionID':
                    if value:
                        ds.AdmissionID = hash_value(value)
                    else:
                        ds.AdmissionID = ''
                elif tag == 'SOPInstanceUID':
                    if value:
                        ds.SOPInstanceUID = hash_value(value)
                    else:
                        ds.SOPInstanceUID = ''
                elif tag == 'StudyInstanceUID':
                    if value:
                        ds.StudyInstanceUID = hash_value(value)
                    else:
                        ds.StudyInstanceUID = ''
                elif tag == 'SeriesInstanceUID':
                    if value:
                        ds.SeriesInstanceUID = hash_value(value)
                    else:
                        ds.SeriesInstanceUID = ''
                elif tag == 'MediaStorageSOPInstanceUID':
                    # This will be handled after the loop
                    pass
                else:
                    del ds[tag]
        else:
            pass

    if 'MediaStorageSOPInstanceUID' in ds.file_meta:
        ds.file_meta.MediaStorageSOPInstanceUID = ds.SOPInstanceUID

    return ds # Ritorna i tag DICOM modificati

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
    return decrypt_value(encrypted_name_hex, key)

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
    return decrypt_value(encrypted_uid_hex, key)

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

    # Applica la cifratura parziale se l'anonimizzazione è 'partial'
    if anonymization_type == 'partial':
        encrypted_instance_uid = partially_encrypt_uid(key, sop_instance_uid)
        # Limita la lunghezza del nome del file a 30 caratteri
        instance_file_name = f"{encrypted_instance_uid[:30]}.dcm"
    else:
        instance_file_name = f"{sop_instance_uid[:30]}.dcm"  # Limita la lunghezza anche per l'anonimizzazione irreversibile

    output_path = os.path.join(series_folder, instance_file_name)
    temp_path = os.path.join(series_folder, f"temp_{instance_file_name}")
    
    # Scarica e anonimizza l'istanza DICOM
    download_instance(study_uid, series_uid, sop_instance_uid, temp_path)
    anonymized_ds = anonymize_dicom(temp_path, patient_name, patient_id, key, anonymization_type)
    anonymized_ds.save_as(output_path)
    logging.info(f"Downloaded and anonymized instance {sop_instance_uid} to {output_path}")

    # Decifratura dei campi se il tipo di anonimizzazione è parziale
    if anonymization_type == 'partial':
        decrypted_values = decrypt_fields(anonymized_ds, key)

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
    else:
        series_folder_name = series_uid[:30]  # Limita la lunghezza a 30 caratteri anche per l'anonimizzazione irreversibile
    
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
    else:
        study_folder_name = study_uid[:30]  # Limita la lunghezza a 30 caratteri anche per l'anonimizzazione irreversibile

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
    dicom_save_path = os.path.join(settings.MEDIA_ROOT, 'dicom_files') # Definisce il percorso dove salvare i file DICOM
    os.makedirs(dicom_save_path, exist_ok=True) # Crea la cartella se non esiste
    absolute_dicom_save_path = os.path.abspath(dicom_save_path) # Ottiene il percorso assoluto
    decoded_file = csv_file.read().decode('utf-8').splitlines()  # Decodifica e divide il file CSV
    reader = csv.reader(decoded_file)
    next(reader, None)  # Salta l'intestazione
    for row in reader:
        patient_name = row[0] # Legge il nome del paziente
        formatted_name = format_patient_name(patient_name) # Formatta il nome del paziente
        logging.info(f"Processing patient: {formatted_name}")
        patient_id = get_patient_id(patient_name, patients_url) # Ottiene l'ID del paziente
        if patient_id:
            key = save_new_key() # Salva una nuova chiave di cifratura
            process_patient(formatted_name, patient_id, studies_url, series_url, instances_url, key,
                            anonymization_type, absolute_dicom_save_path) # Processa il paziente
        else:
            logging.warning(f"Patient name '{formatted_name}' not found.")
    return absolute_dicom_save_path # Ritorna il percorso dove i file DICOM sono stati salvati

