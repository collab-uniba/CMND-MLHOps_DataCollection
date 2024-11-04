import base64
from datetime import datetime, timedelta
import logging
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives import padding
import pydicom

from tesi.settings import ANONYMIZATION_DATE_OFFSET_DAYS, ANONYMIZATION_TIME_OFFSET_MINUTES

def decrypt_aes_cbc(key, iv, ciphertext):
    """
    Decifra un testo cifrato utilizzando AES in modalità CBC con una chiave AES a 256 bit e un Initialization Vector (IV).

    Args:
        key (bytes): Chiave AES utilizzata per la decifratura.
        iv (bytes): L'Initialization Vector di 128 bit (16 byte) utilizzato nella cifratura.
        ciphertext (bytes): Il testo cifrato da decifrare.

    Returns:
        str: Il testo decifrato in formato stringa UTF-8. Se si verifica un errore durante la rimozione del padding,
        viene loggato un messaggio di errore e la funzione restituisce `None`.
    """
    cipher = Cipher(algorithms.AES(key), modes.CBC(iv), backend=default_backend())
    decryptor = cipher.decryptor()
    padded_plaintext = decryptor.update(ciphertext) + decryptor.finalize()
    try:
        unpadder = padding.PKCS7(algorithms.AES.block_size).unpadder()
        plaintext = unpadder.update(padded_plaintext) + unpadder.finalize()
        return plaintext.decode('utf-8')  # Ritorna il testo decifrato come stringa
    except ValueError as e:
        logging.error(f"Error during decryption: {e}")
        return None

def decrypt_value(encrypted_value_hex, key):
    """
    Decifra un valore precedentemente cifrato in formato esadecimale (IV + testo cifrato) utilizzando AES-CBC.

    Args:
        encrypted_value_hex (str): Il valore cifrato in formato esadecimale, che contiene IV e testo cifrato.
        key (bytes): Chiave AES utilizzata per la decifratura.

    Returns:
        str: Il valore decifrato come stringa UTF-8. Se si verifica un errore, viene loggato e restituito un valore vuoto (`""`).
        Se `encrypted_value_hex` è vuoto, restituisce direttamente una stringa vuota.
    """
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
    """
    Ripristina un valore camuffato (data o orario) aggiungendo un offset, riportandolo così al valore originale.

    Args:
        camouflaged_value (str): Il valore camuffato da decifrare, in formato "YYYYMMDD" per le date e "HHMMSS" per gli orari.
        offset (int): L'offset da aggiungere per ottenere il valore originale (in giorni per le date, in minuti per gli orari).
        value_type (str): Il tipo di valore da decifrare, accettando "date" per le date o "time" per gli orari.

    Returns:
        str: Il valore originale, formattato come stringa "YYYYMMDD" per le date o "HHMMSS" per gli orari.
        Ritorna `None` se `camouflaged_value` è vuoto o se si verifica un errore durante il ripristino del valore.
    """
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
    """
    Decifra un nome cifrato in formato esadecimale, utilizzando una chiave AES a 256 bit.
    La funzione supporta il formato `pydicom.valuerep.PersonName`, che verrà convertito in stringa se necessario.

    Args:
        encrypted_name_hex (str o pydicom.valuerep.PersonName): Il nome cifrato in formato esadecimale.
        key (bytes): Chiave AES utilizzata per la decifratura.

    Returns:
        str: Il nome decifrato come stringa UTF-8. Ritorna una stringa vuota se `encrypted_name_hex` è vuoto
        o se si verifica un errore durante la decifratura.
    """
    if encrypted_name_hex:
        try:
            # Verifica se è un'istanza di PersonName
            if isinstance(encrypted_name_hex, pydicom.valuerep.PersonName):
                encrypted_name_hex = str(encrypted_name_hex)

            # Converte il valore esadecimale in byte
            encrypted_name_bytes = bytes.fromhex(encrypted_name_hex)
            iv = encrypted_name_bytes[:16]  # Estrae l'IV
            ciphertext = encrypted_name_bytes[16:]  # Estrae il ciphertext

            # Decifra i dati
            return decrypt_aes_cbc(key, iv, ciphertext)
        except (ValueError, TypeError) as e:
            logging.error(f"Error decrypting name: {e}")
            return ""
    return ""

def decrypt_base64_value(encrypted_value_base64, key):
    """
    Decifra un valore cifrato in formato base64, utilizzando una chiave AES a 256 bit.
    
    Args:
        encrypted_value_base64 (str): Il valore cifrato in formato base64.
        key (bytes): Chiave AES utilizzata per la decifratura.

    Returns:
        str: Il valore decifrato come stringa UTF-8. Ritorna una stringa vuota se `encrypted_value_base64` è vuoto
        o se si verifica un errore durante la decifratura.
    """
    if encrypted_value_base64:
        try:
            # Decodifica il valore base64
            encrypted_value_bytes = base64.b64decode(encrypted_value_base64)
            iv = encrypted_value_bytes[:16]  # Estrae l'IV
            ciphertext = encrypted_value_bytes[16:]  # Estrae il ciphertext

            # Decifra i dati
            return decrypt_aes_cbc(key, iv, ciphertext)
        except (ValueError, TypeError) as e:
            logging.error(f"Error decrypting base64 value: {e}")
            return ""
    return ""


def partially_decrypt_uid(encrypted_uid_hex, key, clear_length=20):
    """
    Decifra parzialmente un UID cifrato, lasciando in chiaro le prime `clear_length` cifre e decifrando il resto.

    Args:
        encrypted_uid_hex (str): L'UID cifrato in formato esadecimale, con le prime `clear_length` cifre lasciate in chiaro.
        key (bytes): Chiave AES utilizzata per la decifratura.
        clear_length (int): Numero di caratteri iniziali dell'UID da lasciare in chiaro.

    Returns:
        str: L'UID decifrato, con le prime `clear_length` cifre che erano già in chiaro e il resto decifrato.
        Se `encrypted_uid_hex` ha meno di `clear_length` caratteri, restituisce l'intero UID senza modifiche.
    """
    if len(encrypted_uid_hex) > clear_length:
        # Prime `clear_length` cifre in chiaro
        clear_part = encrypted_uid_hex[:clear_length]
        # Parte cifrata (in hex) da decifrare
        encrypted_part_hex = encrypted_uid_hex[clear_length:]
        
        # Conversione parte cifrata da hex a byte
        encrypted_part = bytes.fromhex(encrypted_part_hex)
        # Estrai l'IV (primi 16 byte) e il ciphertext
        iv = encrypted_part[:16]
        ciphertext = encrypted_part[16:]
        
        # Decifra la parte cifrata
        decrypted_part = decrypt_aes_cbc(key, iv, ciphertext)
        
        # Ritorna l'UID originale
        return clear_part + decrypted_part
    else:
        # Se meno di `clear_length` caratteri, ritorna tutto in chiaro
        return encrypted_uid_hex

def decrypt_institution_name(encrypted_institution_name, key):
    """
    Decifra parzialmente il nome di un'istituzione, mantenendo in chiaro le prime 3 lettere di ogni parola e decifrando il resto.

    Args:
        encrypted_institution_name (str): Il nome cifrato dell'istituzione, con le prime 3 lettere di ogni parola in chiaro.
        key (bytes): Chiave AES utilizzata per la decifratura.

    Returns:
        str: Il nome dell'istituzione decifrato, con le prime 3 lettere di ogni parola in chiaro e il resto decifrato. 
        Ritorna una stringa vuota se `encrypted_institution_name` è vuoto o se si verifica un errore.
    """
    if encrypted_institution_name:
        try:
            words = encrypted_institution_name.split()
            partially_decrypted_words = []

            for word in words:
                if len(word) > 3:
                    first_three_chars = word[:3]
                    encrypted_remaining_hex = word[3:]
                    # Decifra il resto della parola
                    decrypted_remaining = decrypt_value(encrypted_remaining_hex, key)
                    partially_decrypted_word = first_three_chars + decrypted_remaining
                else:
                    partially_decrypted_word = word
                partially_decrypted_words.append(partially_decrypted_word)
            return " ".join(partially_decrypted_words)
        except Exception as e:
            logging.error(f"Error decrypting institution name: {e}")
            return ""
    else:
        return ""
    
def decrypt_referenced_sop_instance_uid(ds, key, anonymization_type):
    """
    Funzione ricorsiva per decifrare tutti i campi 'Referenced SOP Instance UID' (0008,1155)
    in un dataset DICOM, attraversando le sequenze nidificate.

    Args:
        ds (Dataset): Il dataset DICOM da processare.
        key (bytes): La chiave di cifratura per decifratura parziale.
        anonymization_type (str): Tipo di anonimizzazione ('partial', 'irreversible', 'clear').
    
    Returns:
        None
    """
    # Se il dataset ha il campo 'Referenced SOP Instance UID' (0008,1155), lo decifra
    if hasattr(ds, 'ReferencedSOPInstanceUID'):
        encrypted_uid = str(ds.ReferencedSOPInstanceUID)
        logging.debug(f"Encrypted Referenced SOP Instance UID: {encrypted_uid}")
        
        # Decifra solo se il tipo di anonimizzazione è parziale
        if anonymization_type == 'partial':
            ds.ReferencedSOPInstanceUID = partially_decrypt_uid(encrypted_uid, key)
            logging.debug(f"Decrypted Referenced SOP Instance UID: {ds.ReferencedSOPInstanceUID}")
    
    # Itera su tutti gli attributi del dataset per trovare le sequenze e applicare la funzione ricorsiva
    for elem in ds:
        if elem.VR == 'SQ':  # Se l'elemento è una sequenza
            for item in elem:
                decrypt_referenced_sop_instance_uid(item, key, anonymization_type)

def decrypt_fields(anonymized_ds, key, patient_id_mapping):
    """
    Decifra i campi di un dataset DICOM anonimizzato utilizzando una chiave AES specifica.
    Applica decifratura parziale per gli UID e gestisce offset specifici per i campi di data e ora.

    Args:
        anonymized_ds (Dataset): Il dataset DICOM anonimizzato contenente i campi cifrati.
        key (bytes): Chiave AES per la decifratura dei campi.
        patient_id_mapping (dict): Mappatura in memoria degli ID pseudonimizzati ai PatientID originali.

    Returns:
        dict: Un dizionario contenente i valori decifrati, con i nomi dei campi come chiavi e i dati decifrati come valori.
        I campi di data e ora sono decifrati tenendo conto degli offset di anonimizzazione.
    """
    from tesi_django.dicom.data_processor import (decrypt_patient_name, decrypt_patient_address, decrypt_patient_comments, decrypt_image_comments,
                                                decrypt_admission_id, decrypt_institution_name, partially_decrypt_uid, decrypt_device_serial_number,
                                                decrypt_accession_number, decrypt_other_patient_ids, decrypt_referring_physician_name, decrypt_issuer_of_patient_id,
                                                decrypt_institution_name, decrypt_institution_address, decrypt_date, decrypt_time, decrypt_study_id)

    decrypted_values = {}

    # Decifratura del PatientID utilizzando la mappatura in memoria
    if hasattr(anonymized_ds, 'PatientID') and anonymized_ds.PatientID:
        pseudonymized_id = anonymized_ds.PatientID
        original_patient_id = patient_id_mapping.get(pseudonymized_id)
        if original_patient_id:
            decrypted_values['PatientID'] = original_patient_id
        else:
            logging.error(f"No original Patient ID found for pseudonymized ID: {pseudonymized_id}")
            decrypted_values['PatientID'] = pseudonymized_id  # O None, a seconda delle tue esigenze

    # Lista dei campi da decifrare direttamente
    fields_to_decrypt = [
        ('PatientName', decrypt_patient_name),
        ('SOPInstanceUID', partially_decrypt_uid),
        ('MediaStorageSOPInstanceUID', partially_decrypt_uid),
        ('StudyInstanceUID', partially_decrypt_uid),
        ('SeriesInstanceUID', partially_decrypt_uid),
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
        ('InstanceCreationDate', decrypt_date),
        ('StudyTime', decrypt_time),
        ('SeriesTime', decrypt_time),
        ('AcquisitionTime', decrypt_time),
        ('ContentTime', decrypt_time),
        ('InstanceCreationTime', decrypt_time)
    ]

    # Decifratura dei campi diretti
    for field_name, decrypt_func in fields_to_decrypt:
        if hasattr(anonymized_ds, field_name) and getattr(anonymized_ds, field_name):
            if field_name in ['StudyDate', 'SeriesDate', 'AcquisitionDate', 'ContentDate', 'InstanceCreationDate']:
                decrypted_values[field_name] = decrypt_func(getattr(anonymized_ds, field_name), ANONYMIZATION_DATE_OFFSET_DAYS)
            elif field_name in ['StudyTime', 'SeriesTime', 'AcquisitionTime', 'ContentTime', 'InstanceCreationTime']:
                decrypted_values[field_name] = decrypt_func(getattr(anonymized_ds, field_name), ANONYMIZATION_TIME_OFFSET_MINUTES)
            else:
                decrypted_values[field_name] = decrypt_func(getattr(anonymized_ds, field_name), key)


    # Decifratura dei `Referenced SOP Instance UID` nelle sequenze nidificate
    def decrypt_referenced_uids(sequence):
        """
        Funzione ricorsiva per decifrare i campi `Referenced SOP Instance UID` in tutte le sequenze nidificate.
        """
        for item in sequence:
            # Decifra i `Referenced SOP Instance UID` se presenti
            if 'ReferencedSOPInstanceUID' in item:
                item.ReferencedSOPInstanceUID = partially_decrypt_uid(item.ReferencedSOPInstanceUID, key)
            if 'ReferencedSOPSequence' in item:
                decrypt_referenced_uids(item.ReferencedSOPSequence)
            if 'ReferencedSeriesSequence' in item:
                decrypt_referenced_uids(item.ReferencedSeriesSequence)

    # Applicazione della decifratura alle sequenze
    if 'ReferencedImageSequence' in anonymized_ds:
        decrypt_referenced_uids(anonymized_ds.ReferencedImageSequence)
    if 'ReferencedPerformedProcedureStepSequence' in anonymized_ds:
        decrypt_referenced_uids(anonymized_ds.ReferencedPerformedProcedureStepSequence)
    if 'ReferencedImageEvidenceSequence' in anonymized_ds:
        decrypt_referenced_uids(anonymized_ds.ReferencedImageEvidenceSequence)

    return decrypted_values
