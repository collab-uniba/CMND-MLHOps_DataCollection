# Funzione per decifrare i dati AES-CBC
import base64
from datetime import datetime, timedelta
import logging
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives import padding
import pydicom


def decrypt_aes_cbc(key, iv, ciphertext):
    cipher = Cipher(algorithms.AES(key), modes.CBC(iv), backend=default_backend())
    decryptor = cipher.decryptor()
    padded_plaintext = decryptor.update(ciphertext) + decryptor.finalize()
    try:
        unpadder = padding.PKCS7(algorithms.AES.block_size).unpadder()
        plaintext = unpadder.update(padded_plaintext) + unpadder.finalize()
        return plaintext.decode('utf-8') # Ritorna il testo decifrato come stringa
    except ValueError as e:
        logging.error(f"Error during decryption: {e}")
        return None

def decrypt_value(encrypted_value_hex, key):
    if encrypted_value_hex:
        try:
            encrypted_value_bytes = bytes.fromhex(encrypted_value_hex)
            iv = encrypted_value_bytes[:16]
            ciphertext = encrypted_value_bytes[16:]
            return decrypt_aes_cbc(key, iv, ciphertext)
        except Exception as e:
            logging.error(f"Error decrypting value: {e}")
            return ""
    else:
        return ""

def decrypt_with_offset(camouflaged_value, offset, value_type):
    if camouflaged_value:
        try:
            if value_type == "date":
                date_format = "%Y%m%d"
                value_obj = datetime.strptime(camouflaged_value, date_format)
                original_value_obj = value_obj + timedelta(days=offset)
                return original_value_obj.strftime(date_format)
            elif value_type == "time":
                time_format = "%H%M%S"
                value_obj = datetime.strptime(camouflaged_value, time_format)
                original_value_obj = value_obj + timedelta(minutes=offset)
                return original_value_obj.strftime(time_format)
        except Exception as e:
            logging.error(f"Error decrypting {value_type}: {e}")
            return None
    return None

def decrypt_person_name(encrypted_name_hex, key):
    if encrypted_name_hex:
        try:
            # Verifica se è un'istanza di PersonName
            if isinstance(encrypted_name_hex, pydicom.valuerep.PersonName):
                encrypted_name_hex = str(encrypted_name_hex)

            # Converte il valore esadecimale in byte
            encrypted_name_bytes = bytes.fromhex(encrypted_name_hex)
            iv = encrypted_name_bytes[:16]  # Estrae l'IV
            ciphertext = encrypted_name_bytes[16:]  # Estrae il ciphertext

            # Decripta i dati
            return decrypt_aes_cbc(key, iv, ciphertext)
        except (ValueError, TypeError) as e:
            logging.error(f"Error decrypting name: {e}")
            return ""
    return ""

def decrypt_base64_value(encrypted_value_base64, key):
    if encrypted_value_base64:
        try:
            # Decodifica il valore base64
            encrypted_value_bytes = base64.b64decode(encrypted_value_base64)
            iv = encrypted_value_bytes[:16]  # Estrae l'IV
            ciphertext = encrypted_value_bytes[16:]  # Estrae il ciphertext

            # Decripta i dati
            return decrypt_aes_cbc(key, iv, ciphertext)
        except (ValueError, TypeError) as e:
            logging.error(f"Error decrypting base64 value: {e}")
            return ""
    return ""

def partially_decrypt_uid(encrypted_uid_hex, key, clear_length=20):
    """
    Decifra parzialmente un UID lasciando in chiaro le prime `clear_length` cifre.

    :param encrypted_uid_hex: UID cifrato in formato esadecimale.
    :param key: Chiave di decrittazione AES.
    :param clear_length: Numero di caratteri da lasciare in chiaro.
    :return: UID decifrato parzialmente.
    """
    if len(encrypted_uid_hex) > clear_length:
        # Prime `clear_length` cifre in chiaro
        clear_part = encrypted_uid_hex[:clear_length]
        # Parte cifrata (in hex) da decifrare
        encrypted_part_hex = encrypted_uid_hex[clear_length:]
        
        # Converti la parte cifrata da hex a byte
        encrypted_part = bytes.fromhex(encrypted_part_hex)
        # Estrai l'IV (primi 16 byte) e il ciphertext
        iv = encrypted_part[:16]
        ciphertext = encrypted_part[16:]
        
        # Decifra la parte cifrata
        decrypted_part = decrypt_aes_cbc(key, iv, ciphertext)
        
        # Ricostruisci l'UID originale
        return clear_part + decrypted_part
    else:
        # Se meno di `clear_length` caratteri, ritorna tutto in chiaro
        return encrypted_uid_hex


def decrypt_fields(anonymized_ds, key):
    from tesi_django.dicom.data_processor import (decrypt_patient_name, decrypt_patient_address, decrypt_patient_comments, decrypt_image_comments, decrypt_admission_id, decrypt_institution_name, decrypt_media_storage_sop_instance_uid,
    partially_decrypt_uid, decrypt_device_serial_number, decrypt_accession_number, decrypt_other_patient_ids, decrypt_referring_physician_name, decrypt_issuer_of_patient_id, decrypt_institution_address, decrypt_date, decrypt_time, decrypt_patient_id, decrypt_study_id) # Importazione locale

    decrypted_values = {}
    # Lista dei campi da decrittare
    fields_to_decrypt = [
        ('SOPInstanceUID', partially_decrypt_uid),
        ('MediaStorageSOPInstanceUID', decrypt_media_storage_sop_instance_uid),
        ('StudyInstanceUID', partially_decrypt_uid),
        ('SeriesInstanceUID', partially_decrypt_uid),
        ('PatientName', decrypt_patient_name),
        ('PatientID', decrypt_patient_id),
        ('StudyID', decrypt_study_id),
        ('InstitutionName', decrypt_institution_name),
        ('InstitutionAddress', decrypt_institution_address),
        ('ReferringPhysicianName', decrypt_referring_physician_name),
        ('IssuerOfPatientID', decrypt_issuer_of_patient_id),
        ('OtherPatientIDs', decrypt_other_patient_ids),
        ('PatientAddress', decrypt_patient_address),
        ('PatientComments', decrypt_patient_comments),
        ('DeviceSerialNumber', decrypt_device_serial_number),
        ('AccessionNumber', decrypt_accession_number),
        ('AdmissionID', decrypt_admission_id),
        ('ImageComments', decrypt_image_comments),
        ('StudyDate', decrypt_date),
        ('SeriesDate', decrypt_date),
        ('AcquisitionDate', decrypt_date),
        ('ContentDate', decrypt_date),
        ('StudyTime', decrypt_time),
        ('SeriesTime', decrypt_time),
        ('AcquisitionTime', decrypt_time),
        ('ContentTime', decrypt_time)
    ]

    for field_name, decrypt_func in fields_to_decrypt:
        if hasattr(anonymized_ds, field_name) and getattr(anonymized_ds, field_name):
            if field_name in ['StudyDate', 'SeriesDate', 'AcquisitionDate', 'ContentDate']:
                # Passa l'offset specifico per i campi di data
                decrypted_values[field_name] = decrypt_func(getattr(anonymized_ds, field_name), 30)
            elif field_name in ['StudyTime', 'SeriesTime', 'AcquisitionTime', 'ContentTime']:
                # Passa l'offset specifico per i campi di ora
                decrypted_values[field_name] = decrypt_func(getattr(anonymized_ds, field_name), 40)
            else:
                decrypted_values[field_name] = decrypt_func(getattr(anonymized_ds, field_name), key)

    return decrypted_values
