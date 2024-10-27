from django.shortcuts import render
from tesi import settings
from .forms import PatientCSVForm
from tesi_django.dicom.data_processor import process_patient_list
from django.utils.safestring import mark_safe

# URL del PACS
patients_url = settings.PACS_PATIENTS_URL
studies_url = settings.PACS_STUDIES_URL
series_url = settings.PACS_SERIES_URL
instances_url = settings.PACS_INSTANCES_URL

def mask_name(name):
    parts = name.split()
    if len(parts) == 2:  # nome e cognome
        first_initial = parts[0][0].upper() + '*' * (len(parts[0]) - 1)
        last_initial = parts[1][0].upper() + '*' * (len(parts[1]) - 1)
        return f"{first_initial} {last_initial}"
    else:
        return name[0].upper() + '*' * (len(name) - 1)

def upload_csv(request):
    if request.method == 'POST':
        form = PatientCSVForm(request.POST, request.FILES)
        if form.is_valid():
            csv_file = form.cleaned_data['csv_file']
            anonymization_type = form.cleaned_data['anonymization_type']
    
            try:
                result = process_patient_list(csv_file, patients_url, studies_url, series_url, instances_url, anonymization_type)
                patient_folders = result["dicom_save_path"]
                not_found_patients = result["not_found_patients"]
                
                message = """
                <div class='message-container success-message' style='text-align: center;'>
                    <div class='message-header'>
                        <h3>Operazione completata con successo!</h3>
                    </div>
                    <div class='message-body'>
                        <p>Il file <b>CSV</b> è stato processato correttamente. <br>
                        I file <b>DICOM</b> sono stati scaricati in:</p>
                        <ul style='display: inline-block; text-align: left;'>
                """
                for folder in patient_folders:
                    message += f"<strong>{folder}</strong>"
                
                message += "</ul>"

                if not_found_patients:
                    message += """
                    <button onclick="document.getElementById('not-found-modal').style.display='block'"
                            style="margin-top: 10px; padding: 10px 20px; background-color: red; color: white; border-radius: 5px; border: none; font-size: 16px; cursor: pointer;">
                        Attenzione: Pazienti non trovati
                    </button>

                    <div id='not-found-modal' style='display: none; position: fixed; z-index: 1000; left: 0; top: 0; width: 100%; height: 100%; background-color: rgba(0, 0, 0, 0.6);'>
                        <div style='background-color: white; border-radius: 10px; box-shadow: 0px 4px 15px rgba(0, 0, 0, 0.2); max-width: 400px; margin: 10% auto; padding: 20px; text-align: center;'>
                            <h2 style='color: red; font-size: 20px; margin-bottom: 20px;'>⚠️ Attenzione! ⚠️</h2>
                            <p style='font-size: 16px; color: #000; margin-bottom: 20px;'>I seguenti pazienti non sono stati trovati sul server:</p>
                            <strong><ul style='list-style-type: none; padding: 0; margin: 0; color: #333; font-size: 16px;'>
                    """
                for patient in not_found_patients:
                    masked_name = mask_name(patient)
                    message += f"<li style='margin-bottom: 5px;'>{masked_name}</li>"

                message += """
                        </ul>
                        <button onclick="document.getElementById('not-found-modal').style.display='none'" 
                                style="margin-top: 20px; padding: 10px 20px; background-color: #6c757d; color: white; border: none; border-radius: 5px; font-size: 16px; cursor: pointer;">
                            Chiudi
                        </button>
                    </div>
                </div>
                """

                message += "</div></div>"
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
    
                return render(request, 'tesi_django/success.html', {'message': error_message})
        else:
            return render(request, 'tesi_django/upload_csv.html', {'form': form})
        
    else:
        form = PatientCSVForm()

    return render(request, 'tesi_django/upload_csv.html', {'form': form})
