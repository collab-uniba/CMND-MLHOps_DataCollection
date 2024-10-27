import logging

from tesi_django.dicom.data_processor import *  # Import di tutte le funzioni

# Configurazione del logging
logging.basicConfig(filename='dicom_processing.log', level=logging.DEBUG,
                    format='%(asctime)s - %(levelname)s - %(message)s')
