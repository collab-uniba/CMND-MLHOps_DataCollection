import logging
from django.conf import settings

# Import custom modules
from tesi_django.dicom.data_processor import *  # Import all functions from data_processor

# Configurazione del logging
logging.basicConfig(filename='dicom_processing.log', level=logging.DEBUG,
                    format='%(asctime)s - %(levelname)s - %(message)s')

# Other necessary functions or main code logic can go here.
