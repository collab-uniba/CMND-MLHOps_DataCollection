import logging
from venv import logger
from django.shortcuts import render
from tesi import settings
from tesi_django.dicom.helpers import mask_name
from .forms import PatientCSVForm
from tesi_django.dicom.data_processor import process_patient_list
from django.utils.safestring import mark_safe
from django.utils.html import escape


# URL del PACS
patients_url = settings.PACS_PATIENTS_URL
studies_url = settings.PACS_STUDIES_URL
series_url = settings.PACS_SERIES_URL
instances_url = settings.PACS_INSTANCES_URL

def upload_csv(request):
    if request.method == 'POST':
        form = PatientCSVForm(request.POST, request.FILES)
        if form.is_valid():
            csv_file = form.cleaned_data['csv_file']
            anonymization_type = form.cleaned_data['anonymization_type']
    
            try:
                # Processa il CSV per ottenere i pazienti trovati e non trovati
                result = process_patient_list(csv_file, patients_url, studies_url, series_url, instances_url, anonymization_type)
                found_patients = result.get("found_patients", [])  # Lista dei pazienti trovati
                not_found_patients = result.get("not_found_patients", [])  # Lista dei pazienti non trovati

                # Condizione di errore se nessun paziente è stato trovato nel CSV
                if not found_patients:  # Se nessun paziente è stato trovato, mostra errore
                    error_message = """
                    <div class='message-container error-message' style='text-align: center;'>
                        <div class='message-header'>
                            <h3>Errore: Nessun paziente trovato</h3>
                        </div>
                        <div class='message-body'>
                            <p>Il file caricato non contiene pazienti riconosciuti sul server. Si prega di verificare e riprovare.</p>
                            <ul style='list-style-type: none; padding: 0;'>
                    """
                    for patient in not_found_patients:
                        masked_name = mask_name(patient)
                        error_message += f"<li style='margin-bottom: 5px;'>{escape(masked_name)}</li>"
                    
                    error_message += """
                            </ul>
                        </div>
                    </div>
                    """
                    error_message = mark_safe(error_message)
                    return render(request, 'tesi_django/error.html', {'message': error_message})

                message = """
                <div class='message-container success-message' style='text-align: center;'>
                    <div class='message-header'>
                        <h3 style='color: #144750'>Operazione completata con successo!</h3>
                    </div>
                    <div class='message-body'>
                        <p>Il file <b>CSV</b> è stato processato correttamente. <br>
                        I file <b>DICOM</b> sono stati scaricati in:</p>
                        <p style='display: inline-block; text-align: left;'>
                            <strong>{}</strong>
                        </p>
                """.format(result["dicom_save_path"])

                # Aggiungi il modal di attenzione se ci sono pazienti non trovati
                if not_found_patients:
                    message += """
                    <button onclick="document.getElementById('not-found-modal').style.display='block'"
                            class="not-found-button">
                        Attenzione: Pazienti non trovati
                    </button>

                    <div id='not-found-modal' class='modal-overlay'>
                        <div class='modal-content-not-found'>
                            <h2 class='modal-alert-header'>⚠️ Attenzione! ⚠️</h2>
                            <p class='modal-body'>I seguenti pazienti non sono stati trovati sul server:</p>
                            <ul class='patient-list'>
                    """
                    for patient in not_found_patients:
                        masked_name = mask_name(patient)
                        message += f"<li><strong>{escape(masked_name)}</strong></li>"

                    message += """
                            </ul>
                            <button onclick="document.getElementById('not-found-modal').style.display='none'" class="close-modal-button">
                                Chiudi
                            </button>
                        </div>
                    </div>
                    """


                # Aggiungi il pulsante "Torna alla pagina di caricamento" e chiudi i tag
                message += """
                    <br><br> <!-- Spazio per separare i pulsanti -->
                    <hr class="custom-hr">
                    <button onclick="window.location.href='/tesi/upload_csv/'" class="back-button">
                        Torna alla pagina di caricamento
                    </button>
                    </div>
                </div>
                """

                message = mark_safe(message)

                return render(request, 'tesi_django/success.html', {'message': message})

                
            except Exception as e:
                error_message = """
                <div class='message-container error-message' style='text-align: center;'>
                    <div class='message-header'>
                        <h3>Si è verificato un errore durante il processamento</h3>
                    </div>
                    <div class='message-body'>
                        <p>Errore: {}</p>
                    </div>
                </div>
                """.format(str(e))
                error_message = mark_safe(error_message)
    
                return render(request, 'tesi_django/error.html', {'message': error_message})
        else:
            return render(request, 'tesi_django/upload_csv.html', {'form': form, 'form_errors': form.errors})
    
    else:
        form = PatientCSVForm()

    return render(request, 'tesi_django/upload_csv.html', {'form': form})


