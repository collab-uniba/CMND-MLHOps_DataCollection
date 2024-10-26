import logging
import requests
from requests_toolbelt.multipart import decoder

# Funzione per scaricare un'istanza
def download_instance(study_uid, series_uid, sop_instance_uid, output_path):
    instance_url = f"http://localhost:8080/dcm4chee-arc/aets/DCM4CHEE/rs/studies/{study_uid}/series/{series_uid}/instances/{sop_instance_uid}"
    logging.info(f"Attempting to download from URL: {instance_url}")

    try:
        response = requests.get(instance_url)
        response.raise_for_status()
        #logging.info(f"Successfully received response for {sop_instance_uid}")
    except requests.RequestException as e:
        logging.error(f"Failed to download instance {sop_instance_uid}: {e}")
        return

    content_type = response.headers.get('Content-Type')
    if 'multipart/related' in content_type:
        multipart_data = decoder.MultipartDecoder.from_response(response)
        for part in multipart_data.parts:
            if 'application/dicom' in part.headers[b'Content-Type'].decode('utf-8'):
                with open(output_path, 'wb') as dicom_file:
                    dicom_file.write(part.content)
                logging.info(f"Downloaded DICOM file to {output_path}")
                return
    else:
        logging.warning(f"Warning: Content-Type is not multipart/related. Got {content_type} instead.")
