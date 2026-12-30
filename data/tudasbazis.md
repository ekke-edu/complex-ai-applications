# Hibaelhárító tudásbázis

## A felület nem éri el a backendet
„Nem tudok csatlakozni a backendhez” vagy ConnectionRefusedError a 8000-es porton: nem fut a FastAPI. Indítsd el külön terminálban a make run-api paranccsal, és hagyd nyitva. A Streamlit a http://127.0.0.1:8000 címet hívja.

## Foglalt port
„Address already in use” vagy „port is already allocated”: már fut valami ezen a porton. A projekt a 8000 (FastAPI), 8501 (Streamlit), 9474 és 7687 (Neo4j), 9090 (Prometheus) és 3000 (Grafana) portot használja. Állítsd le a régi folyamatot, vagy írd át a bal oldali portszámot a docker-compose.yml-ben.

## MongoDB nem elérhető
ServerSelectionTimeoutError vagy „mongo:27017: getaddrinfo failed”: a mongo hostnév csak a Docker hálózatán belül él. A backendet a DevContainerben futtasd. Ha azon kívül indítod, a MONGO_URI változóban adj meg elérhető címet.

## Leállt adatbázis konténer
Ha a backend konténerben fut, és a MongoDB vagy a Neo4j mégsem érhető el („Name or service not known”, „No servers found yet”), akkor az adatbázis konténere állt le. A saját gépeden a docker ps -a megmutatja a nevét, a docker start és a név elindítja.

## Neo4j nem elérhető
ServiceUnavailable vagy „Couldn't connect to neo4j:7687”: a Neo4j indulása fél-egy perc, várj, majd próbáld újra. Ha utána sem megy, nézd meg a konténer naplóját a docker logs paranccsal.

## Neo4j bejelentkezés
A Neo4j böngészős felülete a http://localhost:9474 címen van. Kapcsolat: bolt://localhost:7687, felhasználó: neo4j, jelszó: password123. Neo.ClientError.Security.Unauthorized hibánál rossz a jelszó, vagy a régi volume-ban még a korábbi jelszó él.

## Hiányzó Groq kulcs
„Hiányzik a GROQ_API_KEY a .env fájlból”: másold le a .env.example fájlt .env néven a projekt gyökerébe, írd bele a kulcsot, és indítsd újra a backendet. Kulcsot a console.groq.com/keys oldalon lehet kérni.

## Hibás Groq kulcs
401 Unauthorized, „Invalid API Key” vagy invalid_api_key: a kulcs elgépelt vagy törölt. A .env fájlban idézőjel és szóköz nélkül szerepeljen, gsk_ kezdettel. Módosítás után a backendet újra kell indítani.

## Groq kéréskorlát
429 Too Many Requests vagy „Rate limit reached”: elfogyott a percenkénti keret. Várj egy percet. Egy képelemzés két kérés, az ingyenes csomagban percenként egy-két kép fér bele.

## Megszűnt Groq modell
404 model_not_found vagy model_decommissioned: a modell már nem él a Groqnál. A .env fájlban a GROQ_TEXT_MODEL és a GROQ_VISION_MODEL változóval lehet másikat megadni. A képhez olyan modell kell, amelyik képet is fogad.

## Hiányzó Python csomag
ModuleNotFoundError: No module named: nincs telepítve a csomag, vagy nem a DevContainerben futtatod. Add ki a make install parancsot. Ha új csomagot használsz, írd be a requirements.txt fájlba is.

## Rossz mappából indítás
„No module named src”: nem a projekt gyökeréből indítottad. Lépj abba a mappába, ahol a Makefile van, és onnan futtasd a make run-api parancsot.

## Nincs make parancs
„make: command not found” vagy „'make' is not recognized”: Windows terminálban vagy, nem a DevContainerben. VS Code-ban válaszd a Reopen in Container parancsot.

## Nem fut a Docker
„Cannot connect to the Docker daemon” vagy „failed to connect to the docker API”: nem fut a Docker Desktop. Indítsd el, várd meg, amíg fut az engine, és utána nyisd meg újra a konténert.

## A DevContainer nem épül fel
Ha a Reopen in Container hibával leáll, nézd meg a naplót, majd futtasd a Rebuild Container Without Cache parancsot. Gyakori ok a megszakadt letöltés és a betelt lemez. A képfájlok együtt több GB-ot foglalnak.

## Betelt lemez
„No space left on device”: a docker system df megmutatja, mi foglal helyet. A docker image prune a nem használt képeket törli. A docker volume prune adatot is törölhet, ezért azt csak akkor futtasd, ha a MongoDB és a Neo4j tartalma nem kell.

## Kevés memória
Ha egy konténer 137-es kóddal áll le (OOMKilled), elfogyott a memória. Zárd be a nem használt konténereket. A Neo4j itt 512 MB heapet kap, ezt a docker-compose.yml-ben lehet átírni.

## 422-es válasz
422 Unprocessable Entity, „Field required”: a kérésből hiányzik egy mező, vagy rossz a típusa. A válasz loc része megmondja, melyik. A végpontok mezőit a http://localhost:8000/docs oldalon lehet megnézni.

## 500-as válasz
500 Internal Server Error: a backend kódjában történt hiba. A pontos ok a make run-api terminálban látszik, a traceback utolsó sorát nézd.

## 404-es végpont
404 Not Found, „detail: Not Found”: nincs ilyen útvonal. Nézd meg az elérhető végpontokat a /docs oldalon, és ellenőrizd, hogy GET vagy POST kérést küldesz-e. Rossz metódusnál 405 Method Not Allowed jön.

## Nem elfogadott kép
„A fájl nem olvasható képként” vagy 413: csak JPG és PNG tölthető fel, 20 MB-ig. Az iPhone HEIC formátumát előbb át kell alakítani. Az átnevezett kiterjesztés nem elég.

## Vektorméret hiba
„Collection expecting embedding with dimension of 3072, got 384”: a gyűjtemény más embedding modellel készült, a vektorok nem keverhetők. A Gemini 3072, a mostani modell 384 számból álló vektort ad. Állítsd le a backendet, töröld a chroma_db mappát, indítsd újra, és futtasd a make seed parancsot.

## Üres találati lista
Ha egy kérdésre nincs forrás, nézd meg az Adatbázis fület. Ha üres, futtasd a make seed parancsot. Ha van tartalom, fogalmazz konkrétabban, a keresés csak a témában közeli szövegeket adja vissza.

## Lassú első indulás
Az első dokumentumnál a rendszer letölti az embedding modellt, ez kb. 220 MB. Utána a gépen marad, amíg a konténert újra nem építed. Ha megszakad a letöltés, indítsd újra a backendet.

## Hibás modellválasz
„A modell hibás szerkezetű választ adott” (502): a látó modell válasza nem felelt meg a kért JSON-sémának. Próbáld újra. Ha ismétlődik, kisebb vagy élesebb képpel próbálkozz.

## JSON hiba
json.decoder.JSONDecodeError: Expecting value: a szöveg nem érvényes JSON. Gyakran azért, mert a szerver hibaoldalt vagy üres választ küldött. Írasd ki a response.text értékét, mielőtt feldolgozod.

## Behúzási hiba
IndentationError vagy TabError: keveredik a tabulátor és a szóköz, vagy rossz a behúzás. VS Code-ban a Convert Indentation to Spaces parancs rendbe teszi. A projekt 4 szóközt használ.

## None érték
AttributeError: 'NoneType' object has no attribute, vagy TypeError: 'NoneType' object is not subscriptable: a változó None, pedig objektumot vársz. Nézd meg, melyik függvény adta vissza, és mikor nem ad értéket.

## Elfelejtett await
„coroutine was never awaited” vagy „'coroutine' object has no attribute”: aszinkron függvényt await nélkül hívtál. A Motor, a Neo4j és a Groq hívásai elé is await kell, async def függvényen belül.

## Git ütközés
„CONFLICT (content): Merge conflict in”: ugyanazt a sort két ág is módosította. A <<<<<<< és >>>>>>> jelek között válaszd ki, mi maradjon, töröld a jeleket, majd git add és git commit. A git merge --abort visszalép.

## Elutasított git push
„rejected non-fast-forward” vagy „fetch first”: a távoli ágon van olyan commit, ami nálad nincs. Futtasd a git pull --rebase parancsot, oldd meg az ütközéseket, és push újra. 403-nál nincs írási jogod: a saját forkodra tölts fel.

## Kulcs került a gitbe
Ha API kulcsot commitoltál, azonnal vond vissza a szolgáltatónál, és készíts újat. A fájl törlése nem elég, mert az előzményben benne marad. A .env fájlt a projektben a .gitignore kizárja.

## Üres Grafana
A Grafana a http://localhost:3000 címen van, admin / admin belépéssel. „No data” esetén vedd fel a Prometheust adatforrásnak a http://prometheus:9090 címmel. A localhost itt a Grafana konténerét jelentené.

## Prometheus target DOWN
A http://localhost:9090/targets oldalon a fastapi-backend DOWN, ha nem fut a backend. Az app:8000 címet 5 másodpercenként kérdezi le. A mért adatok a backend /metrics végpontján nézhetők meg.

## Eltűnt beszélgetés
A chat az oldal frissítésekor új session_id-t kap, ezért üresen indul. A régi üzenetek megmaradnak a MongoDB mi_kurzus adatbázisában, a chat_history gyűjteményben.
