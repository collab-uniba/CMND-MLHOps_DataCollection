import csv
from django import forms
from tesi.settings import PACS_PATIENTS_URL
from tesi_django.dicom.network_utils import check_patient_id

class CustomSelect(forms.Select):
    """
    Selettore personalizzato per il campo di scelta.

    Estende la classe Select di Django per personalizzare le varie opzioni selezionate nel menu a discesa.
    La prima opzione viene disabilitata di default.
    """
    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        """
        Crea un'opzione per il selettore.

        Args:
            name (str): Nome del campo.
            value (str): Valore dell'opzione.
            label (str): Etichetta dell'opzione.
            selected (bool): Se l'opzione è selezionata.
            index (int): Indice dell'opzione.
            subindex (int): Indice secondario dell'opzione.
            attrs (dict): Attributi dell'opzione.

        Returns:
            dict: Dizionario contenente gli attributi dell'opzione.
        """
        
        option_dict = super().create_option(
            name, value, label, selected, index, subindex=subindex, attrs=attrs
        )
        if index == 0:
            option_dict['attrs']['disabled'] = True
            option_dict['attrs']['selected'] = True
        return option_dict

class PatientCSVForm(forms.Form):
    """
    Modulo per il caricamento e la validazione di un file CSV.

    Questo modulo gestisce l'upload di un file CSV contenente dati relativi ai pazienti e
    la selezione di una modalità di estrazione.
    
    """
    csv_file = forms.FileField(label='Seleziona il file CSV')
    anonymization_type = forms.ChoiceField(
        choices=[
            ('', 'Nessuna modalità selezionata'),
            ('clear', 'Estrazione Standard'),
            ('irreversible', 'Estrazione Anonimizzata'),
            ('partial', 'Estrazione Pseudonimizzata'),
        ],
        label='Seleziona una modalità di estrazione',
        widget=CustomSelect(),
        required=True,
    )

    def clean_csv_file(self):
        """
        Valida il campo relativo al file CSV.

        Verifica che il file caricato sia un CSV valido, controlla che contenga la colonna
        'PatientName' e verfica l'esistenza di ciascun paziente. Se il file non è valido o
        non contiene i pazienti richiesti, solleva un'eccezione.
        
        Returns:
            File: Il file CSV pronto per l'elaborazione.
        """
        csv_file = self.cleaned_data.get('csv_file')

        # 1. Verifica l'estensione del file
        if not csv_file.name.endswith('.csv'):
            raise forms.ValidationError('Il file caricato non ha estensione .csv.')

        try:
            decoded_file = csv_file.read().decode('utf-8-sig')
            csv_file.seek(0)
            lines = decoded_file.splitlines()

            # Specifica il delimitatore corretto
            reader = csv.DictReader(lines, delimiter=',')

            # Controlla se 'PatientName' è presente come colonna
            correct_name = 'patientname'
            fieldnames = [field.strip().lower() for field in reader.fieldnames]
            if correct_name not in fieldnames:
                error_message = f"Errore: l'intestazione del file deve contenere una colonna 'PatientName'. Intestazione trovata: {reader.fieldnames}"
                raise forms.ValidationError(error_message)

            # Nome della colonna con esattezza del caso
            patient_name_col = reader.fieldnames[fieldnames.index(correct_name)]

            # Inizializza la lista per pazienti non trovati
            self.patients_not_found = []

            # 2. Verifica l'esistenza di ciascun paziente
            for row in reader:
                patient_name = row.get(patient_name_col)
                if patient_name and not check_patient_id(patient_name, PACS_PATIENTS_URL):
                    self.patients_not_found.append(patient_name)

            # Imposta un flag se tutti i pazienti sono mancanti
            self.all_patients_not_found = len(self.patients_not_found) == sum(1 for row in reader)

        except UnicodeDecodeError:
            raise forms.ValidationError("Il file caricato potrebbe non essere un CSV valido.")
        except Exception as e:
            raise forms.ValidationError(f"Errore nella lettura del file: {str(e)}")

        # Restituisce il file per l'elaborazione finale
        return csv_file
