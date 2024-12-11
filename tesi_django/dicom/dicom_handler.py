import requests
from requests_toolbelt.multipart import decoder

def download_instance(study_uid, series_uid, sop_instance_uid, output_path):
    """
    Scarica un'istanza DICOM da un server remoto e la salva nel percorso indicato.

    Questa funzione invia una richiesta HTTP GET al server DICOM per ottenere 
    un'istanza DICOM specificata tramite il suo Study UID, Series UID e SOP Instance UID. 
    Se la risposta è in formato multipart/related, estrae la parte contenente il file DICOM 
    e lo salva nel percorso specificato.

    Args:
        study_uid (str): UID dello studio DICOM di cui scaricare l'istanza.
        series_uid (str): UID della serie DICOM contenente l'istanza.
        sop_instance_uid (str): UID dell'istanza DICOM da scaricare.
        output_path (str): Il percorso in cui salvare il file DICOM scaricato.

    Returns:
        None: Se il download ha successo, il file viene salvato nel percorso indicato.
    """
        
    # Costruisce l'URL per la richiesta HTTP basato sugli UID passati
    instance_url = f"http://host.docker.internal:8080/dcm4chee-arc/aets/DCM4CHEE/rs/studies/{study_uid}/series/{series_uid}/instances/{sop_instance_uid}"

    try:
        # Effettua la richiesta GET per ottenere i dati dell'istanza
        response = requests.get(instance_url)
        response.raise_for_status()
    except requests.RequestException as e:
        return
    
    # Controlla il tipo di contenuto della risposta
    content_type = response.headers.get('Content-Type')
    # Se il contenuto è di tipo multipart/related, estrae il file DICOM
    if 'multipart/related' in content_type:
        multipart_data = decoder.MultipartDecoder.from_response(response)
        for part in multipart_data.parts:
            # Verifica che la parte contenga un file DICOM
            if 'application/dicom' in part.headers[b'Content-Type'].decode('utf-8'):
                # Salva il contenuto del file DICOM nel percorso indicato
                with open(output_path, 'wb') as dicom_file:
                    dicom_file.write(part.content)
                return
    else:
        pass