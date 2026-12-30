![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)
![FastAPI](https://img.shields.io/badge/FastAPI-005571?style=flat&logo=fastapi)
![Streamlit](https://img.shields.io/badge/Streamlit-FF4B4B?style=flat&logo=streamlit&logoColor=white)
![Groq](https://img.shields.io/badge/Groq-F55036?style=flat)
![ChromaDB](https://img.shields.io/badge/ChromaDB-FC5E20?style=flat)
![MongoDB](https://img.shields.io/badge/MongoDB-4EA94B?style=flat&logo=mongodb&logoColor=white)
![Neo4j](https://img.shields.io/badge/Neo4j-018bff?style=flat&logo=neo4j&logoColor=white)
![Prometheus](https://img.shields.io/badge/Prometheus-E6522C?style=flat&logo=Prometheus&logoColor=white)
![Pydantic](https://img.shields.io/badge/Pydantic-E92063?style=flat&logo=pydantic&logoColor=white)

# Komplex MI alkalmazások fejlesztése

A projekt célja, hogy a hagyományos "Jupyter Notebook" szintű kísérletezésen túllépve, egy valós, skálázható szoftverarchitektúrát hozzunk létre, amely egy FastAPI backendből, egy Streamlit frontendből, valamint több adatbázisból áll.

---

## Beadandó (Major): hibaelhárító asszisztens

A `feature/06_mlops-docker-grafana` ágra épül. Leírod a hibát vagy feltöltesz róla egy képernyőképet, és az asszisztens megmondja, mi a baj és mit kell tenni.

* **Patch:** Gemini helyett Groq, helyben futó embeddinggel.
* **Minor:** a képelemzés és a chat is a tudásbázisból dolgozik, és megmutatja a forrást.
* **Major:** diagnosztikai ügynök. A modell maga dönti el, mit vizsgál meg a futó rendszeren, és a talált bizonyítékok alapján ad diagnózist.
* **Tudásbázis:** 35 leírás a [data/tudasbazis.md](data/tudasbazis.md) fájlban, próbaképek a [data/mintakepek](data/mintakepek) mappában.

---

##  RAG és a "Memória"

A modern Nagy Nyelvi Modellek (LLM-ek) lenyűgözőek, de van két komoly kihívás velük kapcsolatban:
1. **Nincs friss/privát tudásuk:** Nem látnak bele a vállalatod belső dokumentumaiba.
2. **"Amnéziásak":** Minden HTTP kérést tiszta lappal kezdenek, nem emlékszenek az egy perccel ezelőtt feltett kérdésedre.

Ezt a két problémát oldjuk meg az architektúránkkal:

### 1. RAG (Retrieval-Augmented Generation) és Vektorok
A saját dokumentumainkat vektorokká (számsorozatokká) alakítjuk az **Embedding** technológia segítségével, és egy **ChromaDB vektoradatbázisban** tároljuk. Amikor a felhasználó kérdez, a rendszer megkeresi a leginkább releváns bekezdéseket a térben, és ezt "puskaként" átadja a modellnek.

* **Embedding:** `paraphrase-multilingual-MiniLM-L12-v2`, helyben fut (első indításkor kb. 220 MB letöltés).
* **Darabolás:** mondathatáron, legfeljebb 400 karakter, a címmel együtt vektorizálva.
* **Küszöb:** 0,65 koszinusz-távolság. A `tests/test_retrieval_quality.py` 26 hibaüzenetéből és kérdéséből 24-hez megvan a jó leírás, 15 oda nem illőből egyik sem kap találatot.

### 2. Állapottartó (Stateful) Beszélgetés és NoSQL
Ahhoz, hogy a gép emlékezzen a beszélgetés fonalára, bevezettünk egy **MongoDB (NoSQL) adatbázist**. 
* **Miért NoSQL?** Az MI-vel folytatott beszélgetések (kiküldött promptok, kapott válaszok, metaadatok) természetes módon JSON/dokumentum formátumúak, amire a MongoDB tökéletes választás. A relációs adatbázisok (SQL) ehhez túl merevek lennének.
* A rendszer generál egy `session_id`-t, és minden üzenetváltást letárol, így a következő kérdésnél a FastAPI a teljes beszélgetési előzményt fel tudja tölteni a modell memóriájába.

---

## Technológiai Stack és Architektúra

A projekt a legmodernebb ipari standardokra (Docker Compose) épül:
* **Környezet:** Docker DevContainer (Python App + MongoDB konténerek közös hálózaton).
* **Backend:** `FastAPI` (Aszinkron API), `Motor` (Aszinkron MongoDB driver) és `Pillow` (Memórián belüli képkezelés).
* **Frontend:** `Streamlit` (Modern, Python-alapú chat UI).
* **Adatbázisok:** `ChromaDB` (vektoroknak) és `MongoDB` (munkameneteknek és chat logoknak).
* **MI Integráció:** Hivatalos `groq` SDK. Szöveghez `openai/gpt-oss-120b`, képhez `qwen/qwen3.8-27b` (a `.env` fájlban cserélhetők).

---

## Fejlesztői Környezet Indítása

A projekt a VS Code DevContainerében fut. Minden parancsot az ottani terminálban adj ki, mert az adatbázisok csak a konténerek közös hálózatán érhetők el a beállított néven.

**Előfeltételek:** [Docker Desktop](https://www.docker.com/products/docker-desktop/) és [VS Code](https://code.visualstudio.com/) a *Dev Containers* bővítménnyel. Indítás előtt a Docker Desktop fusson.

**Letöltés:**

```bash
git clone -b feature/07_groq-image-rag https://github.com/Ed3tor/complex-ai-applications.git
cd complex-ai-applications
```

1. **Kulcs:** hozz létre egy `.env` fájlt a projekt gyökerében (minta: `.env.example`). Kulcsot a [Groq Console](https://console.groq.com/keys) oldalán kérhetsz.
   ```env
   GROQ_API_KEY=ide_masold_a_sajat_groq_kulcsod
   ```
   Kulcs nélkül is elindul a backend, de az MI-végpontok `503` hibával jelzik, hogy hiányzik.

2. **Konténerek:** nyisd meg a mappát VS Code-ban, és válaszd a *Dev Containers: Reopen in Container* parancsot. Ez elindítja az összes szolgáltatást, és telepíti a függőségeket. Az első indítás a letöltések miatt több percig is tarthat. Ha utána egy parancsra `command not found` hiba jön, nyiss egy új terminált.

3. **Backend:** az első terminálban.
   ```bash
   make run-api
   ```

4. **Tudásbázis:** egy második terminálban, futó backend mellett. Elég egyszer.
   ```bash
   make seed
   ```

5. **Felület:** ugyanebben a második terminálban.
   ```bash
   make run-app
   ```

| Mi | Cím |
|---|---|
| Felület | http://localhost:8501 |
| API leírás | http://localhost:8000/docs |
| Neo4j | http://localhost:9474 (`neo4j` / `password123`) |
| Prometheus | http://localhost:9090 |
| Grafana | http://localhost:3000 (`admin` / `admin`) |

Tesztek (kulcs és adatbázis nélkül is futnak):

```bash
make test
```

A MongoDB tartalmát a VS Code MongoDB bővítményével nézheted meg, a kapcsolat címe `mongodb://mongo:27017`.

---

## Modulok

### Multimodális Gépi Látás tudásbázissal (Image RAG)
```mermaid
sequenceDiagram
    actor User as Felhasználó (Streamlit)
    participant API as FastAPI Backend
    participant Groq as Groq (látó modell)
    participant Chroma as ChromaDB
    participant Mongo as MongoDB

    User->>API: 1. POST /chat_with_image (kép + kérdés)
    API->>API: 2. Kép ellenőrzése, kicsinyítése (Pillow)
    API->>Groq: 3. Mi látható a képen, és mire keressünk?
    Groq-->>API: 4. Leírás, látható szöveg, keresőkifejezés
    API->>API: 5. A három keresőszöveg vektorizálása helyben
    API->>Chroma: 6. Keresés (keresőkifejezés + látható szöveg + kérdés)
    Chroma-->>API: 7. Legfeljebb 3 releváns részlet
    API->>Groq: 8. Kép + kérdés + számozott források
    Groq-->>API: 9. Válasz és a felhasznált források száma
    API->>Mongo: 10. Kérdés és válasz mentése (Chat History)
    API-->>User: 11. Válasz, források, keresési részletek
```

A kép szöveges vektorokkal közvetlenül nem vethető össze, ezért az első hívás leírja, a második már a képpel és a forrásokkal együtt válaszol. A modell válaszát Pydantic ellenőrzi, a nem létező forrásszámokat eldobjuk.

### Tudásgráfok és GraphRAG (Neo4j)
A vektorok jók a szemantikai hasonlóság keresésére, de a pontos relációk (pl. "Ki kinek a felettese?") megtalálásához hálózatokra van szükség. A bemeneti szövegekből az MI entitás-kapcsolat hármasokat (Triples) nyer ki, amelyeket egy **Neo4j gráfadatbázisban** tárolunk, a felületen pedig a `streamlit-agraph` segítségével vizuálisan, interaktívan is megjelenítünk.

```mermaid
graph LR
    A[Nyers Szöveg] -->|API Kérés| B(Groq gpt-oss-120b)
    B -->|Entitás Kinyerés| C{JSON Triples}
    C -->|Relációk| D[(Neo4j Gráfadatbázis)]
    C -->|Vizuális Render| E[Streamlit UI - Agraph]
```

### Diagnosztikai ügynök
A **Diagnosztika** fülön leírt problémához a modell eszközöket hív, amíg meg nem találja az okot. A lépések élőben látszanak.

```mermaid
graph LR
    U[Probléma] --> M{Groq gpt-oss-120b}
    M -->|eszközhívás| T[Eszköz futtatása]
    T -->|eredmény| M
    M -->|submit_diagnosis| D[Ok, teendők, bizonyíték]
```

| Eszköz | Mit néz meg |
|---|---|
| `check_services` | Elérhető-e a MongoDB, Neo4j, ChromaDB, Prometheus, Grafana |
| `read_errors` | A backend utolsó hibái az eredeti kivétellel |
| `read_metrics` | Kérések és válaszidők a Prometheusból |
| `read_config` | Címek, modellek, van-e kulcs (az értéke nélkül) |
| `read_endpoints` | A valódi végpontok és mezőik |
| `search_knowledge` | A tudásbázis leírásai |

* Az eszközök csak olvasnak, a rendszeren nem változtatnak.
* Vizsgálat nélkül nem fogadunk el diagnózist, létező bizonyíték nélkül pedig csak „bizonytalan” lehet.
* Legfeljebb 7 kör fut, az utolsóban a modellnek diagnózist kell adnia.
* A `/diagnose` végpont soronként egy JSON eseményt küld (NDJSON).
* Korlát: az ügynök a backendben fut és Groqot használ, ezért ezek leállását nem tudja kivizsgálni.

#### Kipróbálás

A konténereket a saját géped termináljából állítsd le, ne a DevContainerből. A nevüket a `docker ps` írja ki.

| Hiba | Előidézés | Kérdés a Diagnosztika fülön |
|---|---|---|
| Leállt MongoDB | `docker stop <mongo konténer>`, majd írj a chatbe | A chat hibát dob, pedig tegnap még ment. |
| Leállt Neo4j | `docker stop <neo4j konténer>`, majd rajzoltass egy gráfot | Nem működik a tudásgráf. |
| Hibás kérés | A `/docs` oldalon hívd meg a `/chat` végpontot `session_id` nélkül | Hibát kapok, amikor a chatet hívom. |

Utána indítsd vissza a konténert (`docker start <konténer>`), és kérdezd meg: „Minden rendben van most?” Az ügynök látja a korábbi hibát, és azt is, hogy már megszűnt.

## Project struktúra

```
/
├── .devcontainer/
│   ├── devcontainer.json
│   └── docker-compose.yml    # Itt van definiálva a Python és a MongoDB konténer
├── src/
│   ├── backend/
│   │   ├── api.py            # FastAPI végpontok
│   │   ├── llm.py            # Groq-hívások és helyi embedding
│   │   ├── agent.py          # Diagnosztikai ügynök ciklusa
│   │   ├── diagnostics.py    # Az ügynök eszközei
│   │   ├── config.py         # Szolgáltatások címei
│   │   ├── seed.py           # Tudásbázis betöltése (make seed)
│   │   ├── knowledge.py      # Darabolás, tárolás és keresés a ChromaDB-ben
│   │   └── vision_rag.py     # Tudásbázisra épülő képelemzés
│   └── client/
│       └── app.py            # Streamlit UI (Feltöltés és Chat felület)
├── data/                     # Tudásbázis és mintaképek
├── tests/                    # Automata tesztek
├── chroma_db/                # Lokális vektoradatbázis (automatikusan létrejön)
├── requirements.txt          # Függőségek (FastAPI, Streamlit, motor, chromadb, stb.)
├── Makefile                  # Egyszerűsített parancsok futtatáshoz
└── .env                      # API kulcsok (NE KÜLDD BE GITHUB-RA!)
```
---

## ⚠️ Ismert jelenségek (Hibatűrés)

Mivel az alkalmazás élő felhőszolgáltatásra (Groq API) támaszkodik, előfordulhatnak átmeneti hibák.
* `429`: elfogyott a Groq kerete. Egy képelemzés két kérés, az ingyenes csomagban percenként egy-két kép fér bele.
* `503`: a Groq nem érhető el, vagy hiányzik a `GROQ_API_KEY`.
* `502`: rossz a kulcs, vagy a modell hibás szerkezetű választ adott.
* Ha a feltöltött képnél a Streamlit figyelmeztetést dob, ellenőrizd, hogy a kiterjesztés szabványos `jpg`, `jpeg` vagy `png` formátumú-e, és mérete nem haladja meg a 20MB-ot.
