from datetime import datetime, timedelta
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives import padding
import secrets
import hashlib
import logging

from tesi import settings

def generate_aes_key():
    """
    Genera una chiave AES di 256 bit (32 byte) utilizzando il modulo secrets per garantire la casualità crittografica.

    Returns:
        bytes: Una chiave AES di 256 bit (32 byte) generata casualmente.
    """
    return secrets.token_bytes(32)  # 256 bit = 32 byte

def generate_iv():
    """
    Genera un Initialization Vector (IV) di 128 bit (16 byte) utilizzando il modulo secrets per garantire la casualità crittografica.

    Returns:
        bytes: Un IV di 128 bit (16 byte) generato casualmente, necessario per cifrare i dati in modalità CBC o altre modalità che richiedono un IV.
    """
    return secrets.token_bytes(16)  # 128 bit = 16 byte

def pad_data(data):
    """
    Applica il padding ai dati per garantirne l’allineamento alla dimensione del blocco AES, utilizzando il sistema di padding PKCS7.
    AES richiede blocchi di 128 bit (16 byte) e questa funzione aggiunge il padding necessario per completare l'ultimo blocco.

    Args:
        data (bytes): I dati da cifrare, che possono non essere multipli della dimensione del blocco AES (128 bit).

    Returns:
        bytes: I dati con il padding PKCS7 applicato, pronti per la cifratura.
    """
    padder = padding.PKCS7(algorithms.AES.block_size).padder()
    padded_data = padder.update(data) + padder.finalize()
    return padded_data

def encrypt_aes_cbc(key, iv, plaintext):
    """
    Cifra i dati in modalità AES-CBC utilizzando una chiave AES a 256 bit e un Initialization Vector (IV) a 128 bit.

    Args:
        key (bytes): La chiave AES di 256 bit (32 byte) da usare per la cifratura.
        iv (bytes): L'Initialization Vector di 128 bit (16 byte) per inizializzare il processo di cifratura.
        plaintext (bytes): I dati in chiaro da cifrare, che verranno prima sottoposti a padding per rispettare la lunghezza del blocco AES.

    Returns:
        bytes: Il testo cifrato risultante dalla cifratura dei dati in chiaro.
    """
    padded_plaintext = pad_data(plaintext)
    cipher = Cipher(algorithms.AES(key), modes.CBC(iv), backend=default_backend())
    encryptor = cipher.encryptor()
    ciphertext = encryptor.update(padded_plaintext) + encryptor.finalize()
    return ciphertext

def encrypt_value(key, value):
    """
    Cifra un valore utilizzando AES-CBC a 256 bit, generando un IV unico per ciascuna operazione di cifratura.

    Args:
        key (bytes): La chiave AES di 256 bit (32 byte) per la cifratura.
        value (str o bytes): Il valore da cifrare. Se `value` è `None` o vuoto, restituisce una stringa vuota.

    Returns:
        bytes: I dati cifrati concatenati con l'IV (IV + dati cifrati). Se `value` è vuoto, restituisce `b''`.
    """
    if value:
        iv = generate_iv()
        value_str = str(value)
        encrypted_data = encrypt_aes_cbc(key, iv, value_str.encode())
        return iv + encrypted_data  # Ritorna IV + dati cifrati
    else:
        return b''
    
def anonymize_referenced_sop_instance_uid(ds, key, anonymization_type):
    """
    Funzione ricorsiva per anonimizzare tutti i campi 'Referenced SOP Instance UID' (0008,1155)
    in un dataset DICOM, attraversando le sequenze nidificate.

    Args:
        ds (Dataset): Il dataset DICOM da processare.
        key (bytes): La chiave di cifratura per anonimizzazione parziale.
        anonymization_type (str): Il tipo di anonimizzazione ('partial' o 'irreversible').
    """
    # Controlla se il dataset ha il campo 'Referenced SOP Instance UID' (0008,1155) e lo anonimizza
    if hasattr(ds, 'ReferencedSOPInstanceUID'):
        referenced_uid = str(ds.ReferencedSOPInstanceUID)
        logging.debug(f"Original Referenced SOP Instance UID: {referenced_uid}")
        
        if anonymization_type == 'partial':
            ds.ReferencedSOPInstanceUID = partially_encrypt_uid(key, referenced_uid)
            logging.debug(f"Partially encrypted Referenced SOP Instance UID: {ds.ReferencedSOPInstanceUID}")
        elif anonymization_type == 'irreversible':
            ds.ReferencedSOPInstanceUID = hash_value(referenced_uid)
            logging.debug(f"Irreversibly hashed Referenced SOP Instance UID: {ds.ReferencedSOPInstanceUID}")
    
    # Itera su tutti gli attributi del dataset per trovare le sequenze e applicare la funzione ricorsiva
    for elem in ds:
        if elem.VR == 'SQ':  # Se l'elemento è una sequenza
            for item in elem:
                anonymize_referenced_sop_instance_uid(item, key, anonymization_type)

def partially_encrypt_uid(key, uid, clear_length=20):
    """
    Cifra parzialmente un UID lasciando in chiaro le prime `clear_length` cifre e cifrando il resto.
    Se l'UID è più corto di `clear_length`, ritorna una stringa vuota.

    Args:
        key (bytes): La chiave AES di 256 bit utilizzata per la cifratura.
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
        # Cifra la parte rimanente
        encrypted_part = encrypt_value(key, to_encrypt_part).hex()
        # Combina la parte in chiaro e quella cifrata
        return clear_part + encrypted_part
    else:
        # Se meno di `clear_length` caratteri, ritorna stringa vuota
        return ""

def partially_encrypt_institution_name(institution_name, key):
    """
    Cifra parzialmente il nome di un'istituzione, lasciando in chiaro le prime 3 lettere di ogni parola e cifrando il resto.

    Args:
        institution_name (str): Il nome dell'istituzione da cifrare parzialmente.
        key (bytes): La chiave AES di 256 bit utilizzata per cifrare le parti del nome.

    Returns:
        str: Il nome dell'istituzione con le prime 3 lettere di ogni parola in chiaro e il resto cifrato in formato esadecimale.
    """
    words = institution_name.split()  # Divide il nome in parole
    partially_encrypted_words = []
    
    for word in words:
        if len(word) > 3:
            first_three_chars = word[:3]  # Lascia le prime 3 lettere in chiaro
            remaining_value = word[3:]  # Cifra solo il resto della parola
            encrypted_remaining = encrypt_value(key, remaining_value)
            partially_encrypted_word = first_three_chars + encrypted_remaining.hex()  # Converti il resto cifrato in esadecimale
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
            logging.error(f"Error anonymizing time: {e}")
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

def save_new_key():
    """
    Genera una nuova chiave AES a 256 bit e la salva su file.

    Returns:
        bytes: La chiave AES generata. La chiave è salvata su disco per il riutilizzo futuro.
            Se il salvataggio fallisce, viene loggato un messaggio di errore e la chiave non è salvata.
    """
    key_file_path = "encryption_key.key"  # Percorso del file dove salvare la chiave
    key = generate_aes_key()  # Genera una nuova chiave AES da 256 bit
    try:
        with open(key_file_path, "wb") as key_file:
            key_file.write(key)  # Scrittura della chiave nel file
        logging.info(f"Generated and saved new encryption key to {key_file_path}")
    except IOError as e:
        logging.error(f"Failed to save encryption key: {e}")
    return key


