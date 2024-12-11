from django.contrib import admin
from django.urls import path, include
from django.shortcuts import redirect

def redirect_to_upload_csv(request):
    """
    Reindirizza la richiesta alla vista per il caricamento del file CSV.

    Questo metodo viene utilizzato per reindirizzare gli utenti alla pagina
    di upload CSV. Viene utilizzato quando si accede alla root
    del sito per iniziare il processo di caricamento dei dati tramite un file CSV.

    Args:
        request (HttpRequest): L'oggetto della richiesta HTTP.

    Returns:
        HttpResponseRedirect: Un oggetto di reindirizzamento che indirizza l'utente alla vista di upload CSV.
    """
    return redirect('tesi/upload_csv/')  # Redirige alla vista upload_csv


urlpatterns = [
    path('', redirect_to_upload_csv),  # Root URL che redirige a /tesi/upload_csv/
    path('admin/', admin.site.urls),
    path('tesi/', include('tesi_django.utils.urls')),  # Include le URL dell'app

]
