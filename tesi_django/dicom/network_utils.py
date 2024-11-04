import logging
import requests

from tesi import settings
from tesi_django.dicom.helpers import format_patient_name

# Configurazione del logging usando i parametri di settings
logging.basicConfig(
    filename=settings.DICOM_LOG_FILE,
    level=getattr(logging, settings.DICOM_LOG_LEVEL),
    format='%(asctime)s - %(levelname)s - %(message)s'
)

def get_patient_id(patient_name, url):
    """
    Ottiene l'ID del paziente corrispondente al nome fornito.

    Args:
        patient_name (str): Nome del paziente per cui recuperare l'ID.
        url (str): URL da cui recuperare i dati del paziente.

    Returns:
        str or None: L'ID del paziente se trovato, altrimenti None se il paziente
        non viene trovato o in caso di errore nella richiesta.
    """
    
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

def get_studies(patient_id, studies_url):
    """
    Recupera gli studi DICOM associati a un dato ID paziente da un server DICOM.

    Args:
        patient_id (str): ID del paziente dal quale recuperare gli studi.
        studies_url (str): URL per il recupero degli studi DICOM.

    Returns:
        list: Una lista di dizionari contenenti i dettagli degli studi DICOM.
        Ritorna una lista vuota in caso di errore o se non vengono trovati studi.
    """

    url_with_patient_id = f"{studies_url}&PatientID={patient_id}"
    try:
        response = requests.get(url_with_patient_id)
        response.raise_for_status()  # Solleva un'eccezione se la richiesta non è andata a buon fine
        return response.json()
    except requests.RequestException as e:
        logging.error(f"Error fetching studies: {e}")  # Logga l'errore se la richiesta fallisce
        return []

def get_series(study_uid, series_url):
    """
    Recupera le serie DICOM associate a uno specifico UID di studio da un server DICOM.

    Args:
        study_uid (str): UID dello studio DICOM dal quale recuperare le serie.
        series_url (str): URL per il recupero delle serie DICOM.

    Returns:
        list: Una lista di dizionari contenenti i dettagli delle serie DICOM.
        Ritorna una lista vuota in caso di errore o se non vengono trovate serie.
    """
    
    url_with_study_uid = f"{series_url}&StudyInstanceUID={study_uid}"
    try:
        response = requests.get(url_with_study_uid)
        response.raise_for_status()  # Solleva un'eccezione se la richiesta non è andata a buon fine
        return response.json()
    except requests.RequestException as e:
        logging.error(f"Error fetching series: {e}")  # Logga l'errore se la richiesta fallisce
        return []

def get_instances(study_uid, series_uid, instances_url):
    """
    Recupera le istanze DICOM associate a una specifica serie e studio da un server DICOM.

    Args:
        study_uid (str): UID dello studio DICOM dal quale recuperare le istanze.
        series_uid (str): UID della serie DICOM specifica all'interno dello studio.
        instances_url (str): URL per il recupero delle istanze DICOM.

    Returns:
        list: Una lista di dizionari contenenti i dettagli delle istanze DICOM. 
        Ritorna una lista vuota in caso di errore o se non vengono trovate istanze.
    """

    url_with_uids = f"{instances_url}&StudyInstanceUID={study_uid}&SeriesInstanceUID={series_uid}"
    try:
        response = requests.get(url_with_uids)
        response.raise_for_status()  # Solleva un'eccezione se la richiesta non è andata a buon fine
        return response.json()
    except requests.RequestException as e:
        logging.error(f"Error fetching instances: {e}")  # Logga l'errore se la richiesta fallisce
        return []

def check_patient_id(patient_name, url):
    """
    Verifica se un paziente esiste nel sistema PACS recuperando il suo ID.
    
    Args:
        patient_name: Nome del paziente da verificare
        url: URL del server PACS per il recupero dei dati dei pazienti

    Returns:
        True se il paziente esiste, False altrimenti
    """
    
    patient_id = get_patient_id(patient_name, url)
    if patient_id:
        return True
    else:
        return False
