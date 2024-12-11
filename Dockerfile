# Usa una versione slim dell'immagine Python per ridurre la superficie di attacco
FROM python:3.11-slim

# Installa le dipendenze necessarie per compilare PyKCS11 e altri pacchetti
RUN apt-get update && apt-get install -y \
    build-essential \
    swig \
    && rm -rf /var/lib/apt/lists/*

# Crea un utente non privilegiato
RUN useradd -m djangouser

# Imposta la directory di lavoro nel container
WORKDIR /tesi_saos

# Copia il file di dipendenze (requirements.txt) nel container
COPY requirements.txt /tesi_saos/

# Installa le dipendenze senza cache
RUN pip install --no-cache-dir -r requirements.txt && \
    rm -rf /root/.cache

# Copia il codice del progetto nella directory di lavoro del container
COPY . /tesi_saos/

# Imposta variabili di ambiente per Django
ENV DJANGO_SETTINGS_MODULE=tesi.settings

# Imposta i permessi corretti sui file di configurazione
RUN chmod 600 /tesi_saos/tesi/settings.py

# Cambia utente
USER djangouser

# Comando per eseguire il server Django
CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]
