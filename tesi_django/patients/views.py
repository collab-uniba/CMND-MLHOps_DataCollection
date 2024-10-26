from django.shortcuts import render
from .forms import PatientCSVForm
from tesi_django.dicom.data_processor import process_patient_list
from django.utils.safestring import mark_safe

# URL del PACS
patients_url = "http://localhost:8080/dcm4chee-arc/aets/DCM4CHEE/rs/patients"
studies_url = "http://localhost:8080/dcm4chee-arc/aets/DCM4CHEE/rs/studies?includefield=all&offset=0"
series_url = "http://localhost:8080/dcm4chee-arc/aets/DCM4CHEE/rs/series?includefield=all&offset=0"
instances_url = "http://localhost:8080/dcm4chee-arc/aets/DCM4CHEE/rs/instances?includefield=all&offset=0"

def upload_csv(request):
    if request.method == 'POST':
        form = PatientCSVForm(request.POST, request.FILES)
        if form.is_valid():
            # Il file CSV è già stato validato
            csv_file = form.cleaned_data['csv_file']
            anonymization_type = form.cleaned_data['anonymization_type']
    
            # Avvia il processo di elaborazione del file CSV e download dei file DICOM
            try:
                patient_folders = process_patient_list(csv_file, patients_url, studies_url, series_url, instances_url, anonymization_type)
                
                # Costruzione del messaggio di successo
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
                
                message += """
                        </ul>
                    </div>
                </div>
                """
                message = mark_safe(message)
                
                # Ritorna il template di successo con il messaggio
                return render(request, 'tesi_django/success.html', {'message': message})
                
            except Exception as e:
                # Costruzione del messaggio di errore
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
    
                # Ritorna il template di successo con il messaggio di errore
                return render(request, 'tesi_django/success.html', {'message': error_message})
        else:
            # Il form non è valido; ritorna il form con gli errori
            return render(request, 'tesi_django/upload_csv.html', {'form': form})
        
    else:
        form = PatientCSVForm()

    return render(request, 'tesi_django/upload_csv.html', {'form': form})

