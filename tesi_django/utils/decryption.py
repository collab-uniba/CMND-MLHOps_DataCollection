import base64
from datetime import datetime, timedelta
import boto3
import environ
from botocore.exceptions import ClientError

from tesi.settings import ANONYMIZATION_DATE_OFFSET_DAYS, ANONYMIZATION_TIME_OFFSET_MINUTES

# Carica le variabili d'ambiente dal file .env
env = environ.Env()
environ.Env.read_env()  # Legge il file .env

# Carica le variabili AWS_KMS_KEY_ID e AWS_REGION dal file .env
AWS_KMS_KEY_ID = env('AWS_KMS_KEY_ID')
AWS_REGION = env('AWS_REGION')

key_id = AWS_KMS_KEY_ID
kms_client = boto3.client('kms', region_name=AWS_REGION)

def decrypt_value_with_kms(encrypted_value):
    """
    Decifra un valore cifrato usando AWS KMS.

    Args:
        encrypted_value (str): il valore cifrato da decifrare (stringa esadecimale).

    Returns:
        str: il valore decifrato, o None se la decifratura fallisce.
    """

    try:
        ciphertext_blob = bytes.fromhex(encrypted_value)

        response = kms_client.decrypt(
            CiphertextBlob=ciphertext_blob
        )

        plaintext = response['Plaintext']
        decrypted_value = plaintext.decode('utf-8')
        return decrypted_value

    except ClientError as e:
        return None
    except Exception as e:
        return None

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
            return None
    return None

def decrypt_person_name(encrypted_patient_name_hex):
    """
    Decifra il nome di un paziente cifrato usando AWS KMS.

    Args:
        encrypted_patient_name_hex (str or any): Il nome del paziente cifrato, che può non essere in formato stringa.
        region_name (str): La regione AWS dove è situata la chiave AWS KMS.

    Returns:
        str: Il nome del paziente decifrato.
        None: Se la decifratura fallisce, ritorna None.
    """

    try:
        # Converte l'input in una stringa se non lo è già
        if not isinstance(encrypted_patient_name_hex, str):
            encrypted_patient_name_hex = str(encrypted_patient_name_hex)

        # Converte l'input esadecimale in byte
        encrypted_patient_name_bytes = bytes.fromhex(encrypted_patient_name_hex)
        
        # Decifra il nome del paziente usando AWS KMS
        response = kms_client.decrypt(
            CiphertextBlob=encrypted_patient_name_bytes
        )
        # Estrae il testo decifrato dalla risposta e convertilo in stringa
        decrypted_patient_name = response['Plaintext'].decode('utf-8')
        return decrypted_patient_name
    except ValueError as ve:
        return None
    except Exception as e:
        return None

def decrypt_base64_value(encrypted_value_base64):
    """
    Decifra un valore cifrato in formato base64, utilizzando AWS KMS.
    
    Args:
        encrypted_value_base64 (str): Il valore cifrato in formato base64.

    Returns:
        str: Il valore decifrato come stringa UTF-8. Ritorna una stringa vuota se `encrypted_value_base64` è vuoto
        o se si verifica un errore durante la decifratura.
    """
    if not encrypted_value_base64:
        return ""
        
    try:
        # Decodifica il valore base64
        encrypted_value_bytes = base64.b64decode(encrypted_value_base64)
        
        # Decifra il valore usando AWS KMS
        response = kms_client.decrypt(
            CiphertextBlob=encrypted_value_bytes
        )
        decrypted_value = response['Plaintext'].decode('utf-8')
        return decrypted_value
    
    except (ValueError, TypeError) as e:
        return ""
    except ClientError as e:
        return ""
    except Exception as e:
        return ""

def partially_decrypt_uid(encrypted_uid_hex, clear_length=20):
    """
    Decifra parzialmente un UID cifrato, lasciando in chiaro le prime `clear_length` cifre e decifrando il resto.

    Args:
        encrypted_uid_hex (str): L'UID cifrato in formato esadecimale, con le prime `clear_length` cifre lasciate in chiaro.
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
        
        decrypted_part = decrypt_value_with_kms(encrypted_part_hex)
        
        # Verifica se la decifratura è riuscita
        if decrypted_part is not None:
            # Ritorna l'UID originale
            return clear_part + decrypted_part
        else:
            return None
    else:
        # Se meno di `clear_length` caratteri, ritorna tutto in chiaro
        return encrypted_uid_hex

def decrypt_institution_name(encrypted_institution_name):
    """
    Decifra parzialmente il nome di un'istituzione, mantenendo in chiaro le prime 3 lettere di ogni parola e decifrando il resto.

    Args:
        encrypted_institution_name (str): Il nome cifrato dell'istituzione, con le prime 3 lettere di ogni parola in chiaro.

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
                    decrypted_remaining = decrypt_value_with_kms(encrypted_remaining_hex)
                    if decrypted_remaining is not None:
                        partially_decrypted_word = first_three_chars + decrypted_remaining
                    else:
                        return ""
                else:
                    partially_decrypted_word = word
                partially_decrypted_words.append(partially_decrypted_word)
            return " ".join(partially_decrypted_words)
        except Exception as e:
            return ""
    else:
        return ""

def decrypt_referenced_sop_instance_uid(ds, anonymization_type):
    """
    Funzione ricorsiva per decifrare tutti i campi 'Referenced SOP Instance UID' (0008,1155)
    in un dataset DICOM, attraversando le sequenze nidificate.

    Args:
        ds (Dataset): Il dataset DICOM da processare.
        anonymization_type (str): Tipo di anonimizzazione ('partial', 'irreversible', 'clear').
    
    Returns:
        None
    """
    # Se il dataset ha il campo 'Referenced SOP Instance UID' (0008,1155), lo decifra
    if hasattr(ds, 'ReferencedSOPInstanceUID'):
        encrypted_uid = str(ds.ReferencedSOPInstanceUID)
        
        # Decifra solo se il tipo di anonimizzazione è parziale
        if anonymization_type == 'partial':
            ds.ReferencedSOPInstanceUID = partially_decrypt_uid(encrypted_uid)
    
    # Itera su tutti gli attributi del dataset per trovare le sequenze e applicare la funzione ricorsiva
    for elem in ds:
        if elem.VR == 'SQ':  # Se l'elemento è una sequenza
            for item in elem:
                decrypt_referenced_sop_instance_uid(item, anonymization_type)

def decrypt_fields(anonymized_ds, patient_id_mapping):
    """
    Decifra i campi di un dataset DICOM anonimizzato utilizzando AWS KMS.
    Applica decifratura parziale per gli UID e gestisce offset specifici per i campi di data e ora.

    Args:
        anonymized_ds (Dataset): Il dataset DICOM anonimizzato contenente i campi cifrati.
        patient_id_mapping (dict): Mappatura in memoria degli ID pseudonimizzati ai PatientID originali.

    Returns:
        dict: Un dizionario contenente i valori decifrati, con i nomi dei campi come chiavi e i dati decifrati come valori.
        I campi di data e ora sono decifrati tenendo conto degli offset di anonimizzazione.
    """
    from tesi_django.dicom.data_processor import (
        decrypt_patient_name, decrypt_patient_address, decrypt_patient_comments, decrypt_image_comments,
        decrypt_admission_id, decrypt_institution_name, partially_decrypt_uid, decrypt_device_serial_number,
        decrypt_accession_number, decrypt_other_patient_ids, decrypt_referring_physician_name, decrypt_issuer_of_patient_id,
        decrypt_institution_address, decrypt_date, decrypt_time, decrypt_study_id
    )

    decrypted_values = {}

    # Decifratura del PatientID utilizzando la mappatura in memoria
    if hasattr(anonymized_ds, 'PatientID') and anonymized_ds.PatientID:
        pseudonymized_id = anonymized_ds.PatientID
        original_patient_id = patient_id_mapping.get(pseudonymized_id)
        if original_patient_id:
            decrypted_values['PatientID'] = original_patient_id
        else:
            decrypted_values['PatientID'] = pseudonymized_id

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
                decrypted_values[field_name] = decrypt_func(getattr(anonymized_ds, field_name))

    def decrypt_referenced_uids(sequence):
        """
        Funzione ricorsiva per decifrare i campi `Referenced SOP Instance UID` in tutte le sequenze nidificate.

        Questa funzione itera su ogni elemento di una sequenza e cerca i campi 'Referenced SOP Instance UID'
        e li decifra. La funzione è ricorsiva per supportare sequenze nidificate di `Referenced SOP Instance UID`
        all'interno di altre sequenze come `ReferencedSOPSequence` e `ReferencedSeriesSequence`.

        Args:
            sequence (list): Una lista di elementi, ciascuno rappresentante una sequenza DICOM. Ogni elemento
                            può contenere un campo `Referenced SOP Instance UID` da decifrare.

        Returns:
            None
        """
        for item in sequence:
            # Decifra i `ReferencedSOPInstanceUID` se presenti
            if 'ReferencedSOPInstanceUID' in item:
                item.ReferencedSOPInstanceUID = partially_decrypt_uid(item.ReferencedSOPInstanceUID)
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
