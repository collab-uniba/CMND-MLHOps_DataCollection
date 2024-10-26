from datetime import datetime, timedelta
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives import padding
import secrets
import hashlib
import logging

from tesi import settings

# Funzione per generare una chiave AES da 256 bit (32 byte)
def generate_aes_key():
    return secrets.token_bytes(32)  # 256 bits = 32 bytes

# Funzione per generare un IV (Initialization Vector) da 128 bit (16 byte)
def generate_iv():
    return secrets.token_bytes(16)  # 128 bits = 16 bytes

# Funzione per aggiungere il padding ai dati (AES richiede blocchi di 128 bit)
def pad_data(data):
    padder = padding.PKCS7(algorithms.AES.block_size).padder()
    padded_data = padder.update(data) + padder.finalize()
    return padded_data

# Funzione per cifrare i dati con AES-CBC a 256 bit
def encrypt_aes_cbc(key, iv, plaintext):
    padded_plaintext = pad_data(plaintext)
    cipher = Cipher(algorithms.AES(key), modes.CBC(iv), backend=default_backend())
    encryptor = cipher.encryptor()
    ciphertext = encryptor.update(padded_plaintext) + encryptor.finalize()
    return ciphertext

# Funzione per cifrare i valori (AES-CBC a 256 bit con IV unico)
def encrypt_value(key, value):
    if value:
        iv = generate_iv()
        value_str = str(value)
        encrypted_data = encrypt_aes_cbc(key, iv, value_str.encode())
        return iv + encrypted_data  # Ritorna IV + dati cifrati
    else:
        return b''
    
# Funzione generica per cifrare parzialmente un UID, lasciando in chiaro le prime N cifre
def partially_encrypt_uid(key, uid, clear_length=20):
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
        # Se meno di `clear_length` caratteri, ritorna tutto in chiaro
        return uid
    
# Funzione per cifrare parzialmente il nome dell'istituzione lasciando le prime 3 lettere di ogni parola in chiaro
def partially_encrypt_institution_name(institution_name, key):
    words = institution_name.split()  # Divide il nome in parole
    partially_encrypted_words = []
    
    for word in words:
        if len(word) > 3:
            first_three_chars = word[:3]  # Lascia le prime 3 lettere in chiaro
            remaining_value = word[3:]  # Cifra solo il resto della parola
            encrypted_remaining = encrypt_value(key, remaining_value)
            partially_encrypted_word = first_three_chars + encrypted_remaining.hex()
        else:
            partially_encrypted_word = word  # Parole con meno di 3 lettere rimangono invariate
        
        partially_encrypted_words.append(partially_encrypted_word)

    return " ".join(partially_encrypted_words)  # Ricombina le parole cifrate parzialmente

# Funzione per anonimizzare una data usando offset parametrizzato
def anonymize_date(original_date):
    if original_date:
        date_format = "%Y%m%d"
        date_obj = datetime.strptime(original_date, date_format)
        offset_days = settings.ANONYMIZATION_DATE_OFFSET_DAYS
        new_date_obj = date_obj - timedelta(days=offset_days)
        return new_date_obj.strftime(date_format)
    return None

# Funzione per anonimizzare un orario usando offset parametrizzato
def anonymize_time(original_time):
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


# Funzione per hashare un valore (anonimizzazione irreversibile con salt)
def hash_value(value):
    if value:
        salt = secrets.token_hex(8) # Genera un salt casuale esadecimale di 16 caratteri
        return hashlib.sha256((salt + value).encode('utf-8')).hexdigest() # Crea un hash SHA256 del valore e del salt
    return None

# Funzione per generare e salvare una nuova chiave di cifratura (AES 256-bit) in modo sicuro
def save_new_key():
    key_file_path = "encryption_key.key" # Percorso del file dove salvare la chiave
    key = generate_aes_key() # Genera una nuova chiave AES da 256 bit
    try:
        with open(key_file_path, "wb") as key_file:
            key_file.write(key) # Scrittura chiave nel file
        logging.info(f"Generated and saved new encryption key to {key_file_path}")
    except IOError as e:
        logging.error(f"Failed to save encryption key: {e}")
    return key




