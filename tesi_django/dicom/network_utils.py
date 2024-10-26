import logging
import requests

# Configurazione del logging
logging.basicConfig(filename='dicom_processing.log', level=logging.DEBUG,
                    format='%(asctime)s - %(levelname)s - %(message)s')

# Funzione per formattare il nome del paziente
def format_patient_name(name):
    formatted_name = name.replace('^', ' ').strip()
    return formatted_name

# Funzione per ottenere l'ID del paziente dal nome
def get_patient_id(patient_name, url):
    try:
        response = requests.get(url)
        response.raise_for_status()
        data = response.json()
    except requests.RequestException as e:
        logging.error(f"Error fetching patient ID: {e}")
        return None

    for record in data:
        if "00100010" in record and "Value" in record["00100010"]:
            record_patient_name = record["00100010"]["Value"][0]["Alphabetic"]
            if format_patient_name(record_patient_name).lower() == format_patient_name(patient_name).lower():
                return record["00100020"]["Value"][0]
    return None

# Funzione per ottenere gli studi relativi a un paziente
def get_studies(patient_id, studies_url):
    url_with_patient_id = f"{studies_url}&PatientID={patient_id}"
    try:
        response = requests.get(url_with_patient_id)
        response.raise_for_status()  # Solleva un'eccezione se la richiesta non è andata a buon fine
        return response.json()
    except requests.RequestException as e:
        logging.error(f"Error fetching studies: {e}")  # Logga l'errore se la richiesta fallisce
        return []

# Funzione per ottenere le serie associate a uno studio
def get_series(study_uid, series_url):
    url_with_study_uid = f"{series_url}&StudyInstanceUID={study_uid}"
    try:
        response = requests.get(url_with_study_uid)
        response.raise_for_status()  # Solleva un'eccezione se la richiesta non è andata a buon fine
        return response.json()
    except requests.RequestException as e:
        logging.error(f"Error fetching series: {e}")  # Logga l'errore se la richiesta fallisce
        return []

# Funzione per ottenere le istanze associate a una serie
def get_instances(study_uid, series_uid, instances_url):
    url_with_uids = f"{instances_url}&StudyInstanceUID={study_uid}&SeriesInstanceUID={series_uid}"
    try:
        response = requests.get(url_with_uids)
        response.raise_for_status()  # Solleva un'eccezione se la richiesta non è andata a buon fine
        return response.json()
    except requests.RequestException as e:
        logging.error(f"Error fetching instances: {e}")  # Logga l'errore se la richiesta fallisce
        return []
