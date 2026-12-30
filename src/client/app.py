import json
import uuid
import streamlit as st
import requests
from streamlit_agraph import agraph, Node, Edge, Config


API_BASE_URL = "http://127.0.0.1:8000"


def error_detail(response):
    """A backend magyarázó üzenete, ha van; különben a nyers válasz."""
    try:
        return response.json()["detail"]
    except (ValueError, KeyError, TypeError):
        return response.text


st.set_page_config(page_title="Hibaelhárító asszisztens",
                   page_icon="🛠️", layout="centered")

st.title("🛠️ Hibaelhárító asszisztens")

tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs([
    "📚 Új leírás",
    "💬 Chat",
    "🗂️ Tudásbázis",
    "👁️ Képelemzés",
    "🕸️ Tudásgráf",
    "🩺 Diagnosztika"
])

with tab1:
    st.header("Új leírás")
    doc_title = st.text_input("Cím")
    doc_text = st.text_area("Szöveg", height=200)

    if st.button("Mentés", type="primary"):
        if doc_text.strip() == "":
            st.warning("Kérlek, írj be valamilyen szöveget!")
        else:
            with st.spinner('Mentés...'):
                try:
                    response = requests.post(
                        f"{API_BASE_URL}/add_document",
                        json={"title": doc_title, "text": doc_text}
                    )
                    if response.status_code == 200:
                        data = response.json()
                        st.success(data.get("message"))
                    else:
                        st.error(f"Hiba a szerver oldalon: {response.text}")
                except requests.exceptions.ConnectionError:
                    st.error(
                        "❌ Nem tudok csatlakozni a FastAPI backendhez. Biztosan elindítottad az Uvicornt?")

with tab3:
    st.header("Leírások")
    try:
        response = requests.get(f"{API_BASE_URL}/list_documents")
        if response.status_code == 200:
            documents = response.json()["documents"]
            st.caption(f"{len(documents)} leírás")
            search = st.text_input("Szűrés", placeholder="pl. docker")
            for doc in sorted(documents, key=lambda d: d["title"]):
                if search.lower() in f"{doc['title']} {doc['text']}".lower():
                    with st.expander(doc["title"]):
                        st.write(doc["text"])
        else:
            st.error(error_detail(response))
    except requests.exceptions.ConnectionError:
        st.error("❌ Nem tudok csatlakozni a backendhez.")

if "session_id" not in st.session_state:
    st.session_state.session_id = str(uuid.uuid4())
    st.session_state.chat_history = []

with tab2:
    with st.expander("Egyszeri kérdés, előzmény nélkül"):
        user_query = st.text_input(
            "Kérdés")

        if st.button("Válasz generálása", type="primary"):
            if user_query.strip() == "":
                st.warning("Kérlek, írd be a kérdésed!")
            else:
                with st.spinner('Keresés az adatbázisban és válasz generálása...'):
                    try:
                        response = requests.post(
                            f"{API_BASE_URL}/ask_rag",
                            json={"prompt": user_query}
                        )

                        if response.status_code == 200:
                            data = response.json()

                            st.markdown("**Válasz**")
                            st.write(data.get("llm_response"))

                            st.caption(data.get("retrieved_context"))
                        else:
                            st.error(f"Hiba a szerver oldalon: {response.text}")
                    except requests.exceptions.ConnectionError:
                        st.error("❌ Nem tudok csatlakozni a backendhez.")

    st.header("Beszélgetés")

    for msg in st.session_state.chat_history:
        with st.chat_message("user" if msg["role"] == "user" else "assistant"):
            st.markdown(msg["content"])
            if msg.get("sources"):
                st.caption("Forrás: " + ", ".join(msg["sources"]))

    if prompt := st.chat_input("Írj egy üzenetet..."):

        with st.chat_message("user"):
            st.markdown(prompt)
        st.session_state.chat_history.append(
            {"role": "user", "content": prompt})

        with st.chat_message("assistant"):
            with st.spinner("Gondolkodik..."):
                try:
                    response = requests.post(
                        f"{API_BASE_URL}/chat",
                        json={
                            "session_id": st.session_state.session_id,
                            "prompt": prompt
                        }
                    )

                    if response.status_code == 200:
                        data = response.json()
                        llm_reply = data.get("response")
                        sources = data.get("sources", [])
                        st.markdown(llm_reply)
                        if sources:
                            st.caption("Forrás: " + ", ".join(sources))

                        st.session_state.chat_history.append(
                            {"role": "model", "content": llm_reply, "sources": sources})
                    elif response.status_code in (429, 503):
                        st.warning(f"⚠️ {error_detail(response)}")
                    else:
                        st.error(
                            f"Hiba a szerver oldalon: {response.text}")
                except Exception:
                    st.error("❌ Nem tudok csatlakozni a backendhez.")

with tab4:
    st.header("Képernyőkép elemzése")

    uploaded_file = st.file_uploader(
        "Kép a hibáról", type=["jpg", "jpeg", "png"])

    if uploaded_file is not None:
        st.image(uploaded_file)

        vision_prompt = st.text_input(
            "Kérdés", value="Mi a hiba, és hogyan javítsam?")

        if st.button("Elemzés", type="primary"):
            with st.spinner('Elemzés...'):
                try:
                    files = {
                        "file": (uploaded_file.name, uploaded_file.getvalue(), uploaded_file.type)
                    }
                    data = {
                        "session_id": st.session_state.session_id,
                        "prompt": vision_prompt
                    }

                    response = requests.post(
                        f"{API_BASE_URL}/chat_with_image",
                        files=files,
                        data=data
                    )

                    if response.status_code == 200:
                        res_data = response.json()
                        st.info(res_data.get("response"))

                        # A sorszám egyezik a válaszban lévő [1], [2] hivatkozásokkal.
                        used = [(number, source) for number, source
                                in enumerate(res_data.get("sources", []), 1)
                                if source["used"]]
                        for number, source in used:
                            with st.expander(f"[{number}] {source['title']}"):
                                st.write(source["text"])
                        if not used:
                            st.caption("Nincs hozzá leírás, a válasz csak a képre épül.")

                        with st.expander("Részletek"):
                            st.write(f"**A képen:** {res_data.get('image_description')}")
                            st.write(f"**Keresés:** {res_data.get('search_query')}")
                            for source in res_data.get("sources", []):
                                st.write(
                                    f"- {source['title']} (távolság: {source['distance']:.2f})")

                        st.session_state.chat_history.append(
                            {"role": "user", "content": f"[Kép elemzése: {uploaded_file.name}] {vision_prompt}"})
                        st.session_state.chat_history.append(
                            {"role": "model", "content": res_data.get("response")})

                    elif response.status_code in (429, 503):
                        st.warning(f"⚠️ {error_detail(response)}")
                    else:
                        st.error(f"Hiba a szerveren: {error_detail(response)}")
                except Exception as e:
                    st.error(f"❌ Kapcsolódási hiba: {e}")

with tab5:
    st.header("Tudásgráf")

    graph_text = st.text_area(
        "Szöveg", height=150,
        placeholder="Pl.: A Streamlit a FastAPI backendet hívja, a backend MongoDB-ben tárolja a beszélgetéseket.")

    if st.button("Gráf rajzolása"):
        if graph_text.strip() == "":
            st.warning("Kérlek, írj be valamilyen szöveget!")
        else:
            with st.spinner("Szöveg elemzése és gráf építése..."):
                try:
                    response = requests.post(
                        f"{API_BASE_URL}/extract_graph",
                        json={"text": graph_text}
                    )

                    if response.status_code == 200:
                        data = response.json()
                        extracted_data = data.get("extracted_data", [])

                        if extracted_data:
                            st.success(f"✅ {data.get('message')}")
                            nodes = []
                            edges = []
                            added_nodes = set()

                            for rel in extracted_data:
                                source = rel.get("source")
                                target = rel.get("target")
                                relation = rel.get("relationship")

                                if source not in added_nodes:
                                    nodes.append(
                                        Node(id=source, label=source, size=25, color="#4CAF50"))
                                    added_nodes.add(source)
                                if target not in added_nodes:
                                    nodes.append(
                                        Node(id=target, label=target, size=25, color="#2196F3"))
                                    added_nodes.add(target)

                                edges.append(
                                    Edge(source=source, label=relation, target=target, color="#FF9800"))

                            config = Config(width="100%",
                                            height=700,
                                            directed=True,
                                            hierarchical=False,
                                            nodeHighlightBehavior=True,
                                            highlightColor="#F7A7A6",
                                            collapsible=False,
                                            link={'labelProperty': 'label',
                                                  'renderLabel': True},
                                            physics={
                                                "barnesHut": {
                                                    "gravitationalConstant": -30000,
                                                    "centralGravity": 0.3,
                                                    "springLength": 250,
                                                    "springConstant": 0.05,
                                                    "avoidOverlap": 1
                                                }
                                            })

                            return_value = agraph(nodes=nodes,
                                                  edges=edges,
                                                  config=config)

                            with st.expander("Kapcsolatok táblázatban"):
                                st.table(extracted_data)
                        else:
                            st.info(data.get("message"))
                    else:
                        st.error(f"Hiba a szerver oldalon: {response.text}")
                except Exception as e:
                    st.error(f"❌ Kapcsolódási hiba: {e}")

TOOL_LABELS = {
    "check_services": "Szolgáltatások ellenőrzése",
    "read_errors": "Backend hibák átnézése",
    "read_metrics": "Mérések lekérdezése",
    "read_config": "Beállítások ellenőrzése",
    "read_endpoints": "Végpontok átnézése",
    "search_knowledge": "Keresés a leírásokban",
}


def step_label(event):
    label = TOOL_LABELS.get(event["tool"], event["tool"])
    details = ", ".join(str(value) for value in event["arguments"].values())
    return f"{event['number']}. {label}" + (f": {details}" if details else "")


with tab6:
    st.header("Diagnosztika")

    problem = st.text_area(
        "Mi a probléma?", placeholder="Pl.: A chat hibát dob, pedig tegnap még ment.")

    if st.button("Vizsgálat", type="primary"):
        if problem.strip() == "":
            st.warning("Írd le, mi a probléma!")
        else:
            diagnosis = None
            try:
                with st.status("Vizsgálat...", expanded=True) as status:
                    with requests.post(
                        f"{API_BASE_URL}/diagnose",
                        json={"session_id": st.session_state.session_id, "problem": problem},
                        stream=True
                    ) as response:
                        if response.status_code != 200:
                            status.update(label="A vizsgálat nem indult el", state="error")
                            st.error(error_detail(response))
                        else:
                            for line in response.iter_lines():
                                event = json.loads(line)
                                if event["type"] == "step":
                                    st.write(step_label(event))
                                    st.json(event["result"], expanded=False)
                                elif event["type"] == "error":
                                    status.update(label="A vizsgálat megszakadt", state="error")
                                    st.error(event["detail"])
                                else:
                                    diagnosis = event
                                    status.update(label="Vizsgálat kész", state="complete")
            except requests.exceptions.RequestException:
                st.error("❌ Megszakadt a kapcsolat a backenddel.")

            if diagnosis:
                solution = "\n".join(
                    f"{i}. {step}" for i, step in enumerate(diagnosis["solution"], 1))
                st.info(f"{diagnosis['cause']}\n\n{solution}")
                evidence = ", ".join(f"{n}." for n in diagnosis["evidence"])
                st.caption(f"Bizonyosság: {diagnosis['confidence']}"
                           + (f" · Bizonyíték: {evidence} lépés" if evidence else ""))

                st.session_state.chat_history.append(
                    {"role": "user", "content": f"[Diagnosztika] {problem}"})
                st.session_state.chat_history.append(
                    {"role": "model", "content": f"{diagnosis['cause']}\n\n{solution}"})
