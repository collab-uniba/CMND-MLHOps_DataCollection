# Guida all'Avvio della Web App

Segui questi semplici passaggi per avviare la web app:

## 1. Scarica il Codice Sorgente
Assicurati di avere il codice sorgente disponibile sul tuo computer. Puoi clonare il repository usando il seguente comando Git:

```bash
git clone https://github.com/collab-uniba/CMND-MLHOps_DataCollection.git
```
In alternativa, puoi scaricare il codice sorgente come file ZIP direttamente da GitHub.

## 2. Accedi alla cartella del progetto
Apri il terminale e naviga fino alla cartella tesi_saos:

```bash
cd CMND-MLHOps_DataCollection
```

## 3. Configura le variabili d'ambiente
Crea un file .env nella root del progetto (nella stessa cartella del file manage.py) e inserisci le seguenti variabili, personalizzandole in base alle tue necessità:

```bash
SECRET_KEY = 'your_secret_django_key'
AWS_ACCESS_KEY_ID="your_access_id"
AWS_SECRET_ACCESS_KEY="your_secret_access_key"
AWS_REGION="your_region"
AWS_KMS_KEY_ID = "your_key_id"
DJANGO_SETTINGS_MODULE=tesi.settings
LDAP_BASE_DN = dc=example,dc=com
LDAP_ROOTPASS = secret
POSTGRES_DB = pacsdb
POSTGRES_USER = pacs
POSTGRES_PASSWORD = pacs
```
**Nota**: Non è necessario installare manualmente le dipendenze, poichè Docker gestirà tutto. Assicurati di sostituire i valori con quelli effettivi per il tuo ambiente. Per procedere correttamente, dovrai aver creato una chiave con AWS KMS. 

## 4. Avvia i container Docker
Esegui il comando seguente per avviare tutti i servizi definiti nel file docker-compose.yml. Questo comando scaricherà le immagini Docker necessarie e avvierà i container.

```bash
docker-compose up -d
```
## 5. Verifica che i container siano attivi
Puoi verificare che i container siano in esecuzione con il comando:

```bash
docker-compose ps
```

Questo comando mostrerà lo stato dei container, assicurandoti che siano correttamente avviati.

## 6. Accedi all'applicazione web
Una volta avviato tutto, puoi accedere all'applicazione web dal tuo browser all'indirizzo:

```bash
http://localhost:8000
```
