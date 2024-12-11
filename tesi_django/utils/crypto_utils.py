from datetime import datetime, timedelta
import boto3
import secrets
import hashlib
from botocore.exceptions import ClientError
import environ

from tesi import settings

def anonymize_referenced_sop_instance_uid(ds, key_id, anonymization_type):
    """
    Funzione per anonimizzare tutti i campi 'Referenced SOP Instance UID' (0008,1155)
    in un dataset DICOM, attraversando le sequenze nidificate.

    Args:
        ds (Dataset): Il dataset DICOM da processare.
        key_id (str): L'ID della chiave KMS da utilizzare per la cifratura.
        anonymization_type (str): Il tipo di anonimizzazione ('partial' o 'irreversible').
    """
    # Controlla se il dataset ha il campo 'Referenced SOP Instance UID' (0008,1155) e lo anonimizza
    if hasattr(ds, 'ReferencedSOPInstanceUID'):
        referenced_uid = str(ds.ReferencedSOPInstanceUID)
        
        if anonymization_type == 'partial':
            # Usa la funzione di cifratura parziale per il UID
            ds.ReferencedSOPInstanceUID = partially_encrypt_uid_with_kms(key_id, referenced_uid)
        elif anonymization_type == 'irreversible':
            # Usa la funzione hash per anonimizzare irreversibilmente
            ds.ReferencedSOPInstanceUID = hash_value(referenced_uid)
    
    # Itera su tutti gli attributi del dataset per trovare le sequenze e applicare la funzione ricorsiva
    for elem in ds:
        if elem.VR == 'SQ':  # Se l'elemento è una sequenza
            for item in elem:
                anonymize_referenced_sop_instance_uid(item, key_id, anonymization_type)

def partially_encrypt_uid_with_kms(key_id, uid, clear_length=20):
    """
    Cifra parzialmente un UID lasciando in chiaro le prime `clear_length` cifre e cifrando il resto.
    Se l'UID è più corto di `clear_length`, ritorna una stringa vuota.

    Args:
        key_id (str): L'ID della chiave KMS utilizzata per la cifratura.
        uid (str): L'UID da cifrare parzialmente.
        clear_length (int): Il numero di caratteri iniziali dell'UID da lasciare in chiaro (default 20).

    Returns:
        str: L'UID parzialmente cifrato, con le prime `clear_length` cifre in chiaro e il resto cifrato in formato esadecimale.
            Ritorna una stringa vuota se l'UID ha meno di `clear_length` caratteri.
    """
    if len(uid) > clear_length:
        # Prime `clear_length` cifre lasciate in chiaro
        clear_part = uid[:clear_length]
        # Parte rimanente da cifrare
        to_encrypt_part = uid[clear_length:]
        # Cifra la parte rimanente usando AWS KMS
        encrypted_part_hex = encrypt_value_with_kms(to_encrypt_part, key_id)
        if encrypted_part_hex:
            # Combina la parte in chiaro e quella cifrata
            return clear_part + encrypted_part_hex
        else:
            return ""
    else:
        # Se meno di `clear_length` caratteri, ritorna stringa vuota
        return ""

def partially_encrypt_institution_name_with_kms(institution_name, key_id):
    """
    Cifra parzialmente il nome di un'istituzione, lasciando in chiaro le prime 3 lettere di ogni parola
    e cifrando il resto utilizzando AWS KMS.

    Args:
        institution_name (str): Il nome dell'istituzione da cifrare parzialmente.
        key_id (str): L'ID della chiave KMS da utilizzare per la cifratura.

    Returns:
        str: Il nome dell'istituzione con le prime 3 lettere di ogni parola in chiaro e il resto cifrato.
    """
    words = institution_name.split()  # Divide il nome in parole
    partially_encrypted_words = []
    
    for word in words:
        if len(word) > 3:
            first_three_chars = word[:3]  # Lascia le prime 3 lettere in chiaro
            remaining_value = word[3:]  # Cifra solo il resto della parola
            encrypted_remaining = encrypt_value_with_kms(remaining_value, key_id)
            if encrypted_remaining:
                partially_encrypted_word = first_three_chars + encrypted_remaining  # Già in formato esadecimale
            else:
                partially_encrypted_word = word
        else:
            partially_encrypted_word = word  # Parole con meno di 3 lettere rimangono invariate
        
        partially_encrypted_words.append(partially_encrypted_word)

    return " ".join(partially_encrypted_words)  # Ricombina le parole cifrate parzialmente

def anonymize_date(original_date):
    """
    Anonimizza una data sottraendo un offset di giorni parametrizzato.

    Args:
        original_date (str): La data originale in formato stringa "YYYYMMDD".

    Returns:
        str: La data anonimizzata in formato "YYYYMMDD" con l'offset di giorni applicato.
            Ritorna `None` se `original_date` è `None`.
    """
    if original_date:
        date_format = "%Y%m%d"
        date_obj = datetime.strptime(original_date, date_format)
        offset_days = settings.ANONYMIZATION_DATE_OFFSET_DAYS
        new_date_obj = date_obj - timedelta(days=offset_days)
        return new_date_obj.strftime(date_format)
    return None

def anonymize_time(original_time):
    """
    Anonimizza un orario sottraendo un offset di minuti parametrizzato.

    Args:
        original_time (str): L'orario originale in formato stringa "HHMMSS" o "HHMMSS.sss" (con o senza millisecondi).

    Returns:
        str: L'orario anonimizzato in formato "HHMMSS" con l'offset di minuti applicato.
            Ritorna `None` se `original_time` è `None` o se si verifica un errore.
    """
    if original_time:
        try:
            time_format = "%H%M%S.%f" if '.' in original_time else "%H%M%S"
            time_obj = datetime.strptime(original_time, time_format)
            offset_minutes = settings.ANONYMIZATION_TIME_OFFSET_MINUTES
            new_time_obj = time_obj - timedelta(minutes=offset_minutes)
            return new_time_obj.strftime("%H%M%S")
        except ValueError as e:
            return None
    return None

def hash_value(value):
    """
    Genera un hash SHA-256 irreversibile di un valore, concatenandolo con un salt casuale per migliorare la sicurezza.

    Args:
        value (str): Il valore da anonimizzare tramite hashing, combinato con un salt casuale.

    Returns:
        str: L'hash SHA-256 esadecimale del valore con il salt. Ritorna `None` se `value` è `None`.
    """
    if value:
        salt = secrets.token_hex(8)  # Genera un salt casuale esadecimale di 16 caratteri
        return hashlib.sha256((salt + value).encode('utf-8')).hexdigest()  # Crea un hash SHA-256 del valore e del salt
    return None

def encrypt_value_with_kms(value, key_id=None):
    """
    Cifra un valore usando AWS KMS con una specifica chiave.

    Args:
        value (str, int, bytes, etc.): Il valore da cifrare.
        key_id (str, optional): AWS KMS Key ID da usare per la cifratura.

    Returns:
        str: Il valore cifrato in formato esadecimale, o None se la cifratura fallisce.
    """
    # Carica le variabili d'ambiente dal file .env
    env = environ.Env()
    environ.Env.read_env()  # Legge il file .env

    # Carica le variabili AWS_KMS_KEY_ID e AWS_REGION dal file .env
    AWS_KMS_KEY_ID = env('AWS_KMS_KEY_ID')
    AWS_REGION = env('AWS_REGION')

    key_id = AWS_KMS_KEY_ID
    kms_client = boto3.client('kms', region_name=AWS_REGION)

    try:
        # Converti il valore in bytes
        if isinstance(value, str):
            plaintext = value.encode('utf-8')
        elif isinstance(value, bytes):
            plaintext = value
        else:
            plaintext = str(value).encode('utf-8')

        # Richiama l'API AWS KMS per cifrare il valore
        response = kms_client.encrypt(
            KeyId=key_id,
            Plaintext=plaintext
        )
        # Converti il valore cifrato in formato esadecimale
        encrypted_value = response['CiphertextBlob'].hex()
        return encrypted_value

    except ClientError as e:
        return None
    except Exception as e:
        return None
