"""Az MI-szolgáltatások egy helyen: Groq a generáláshoz, helyi modell az embeddinghez."""
import asyncio
import os
from functools import lru_cache
from typing import Annotated, TypeVar

from groq import AsyncGroq
from pydantic import AfterValidator, BaseModel, ConfigDict, ValidationError

TEXT_MODEL = os.getenv("GROQ_TEXT_MODEL", "openai/gpt-oss-120b")
VISION_MODEL = os.getenv("GROQ_VISION_MODEL", "qwen/qwen3.8-27b")

# A Groq nem ad embedding modellt, ezért ez a saját gépen fut (kb. 220 MB, magyarul is tud).
EMBEDDING_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"

T = TypeVar("T", bound=BaseModel)


class InvalidModelOutput(Exception):
    """A modell válasza nem a kért szerkezetű."""


def _not_blank(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("üres mező")
    return value


# Szöveg, amely nem lehet üres vagy csupa szóköz. A modell válaszainak ellenőrzéséhez.
FilledText = Annotated[str, AfterValidator(_not_blank)]


class GroundedAnswer(BaseModel):
    """Válasz a felhasznált források sorszámával."""
    model_config = ConfigDict(extra="forbid")

    answer: FilledText
    used_sources: list[int]


def create_groq_client() -> AsyncGroq | None:
    """Kulcs nélkül None: a backend ettől még elindul, csak az MI-végpontok nem élnek."""
    api_key = os.getenv("GROQ_API_KEY")
    # Kéréskorlátnál a Groq megmondja, mennyit kell várni; ezt a kliens kivárja.
    return AsyncGroq(api_key=api_key, max_retries=4) if api_key else None


async def ask_text(client: AsyncGroq, messages: list[dict]) -> str:
    completion = await client.chat.completions.create(
        model=TEXT_MODEL, messages=messages, include_reasoning=False)
    answer = completion.choices[0].message.content or ""
    if not answer.strip():
        raise InvalidModelOutput("A modell üres választ adott.")
    return answer


async def ask_json(
    client: AsyncGroq, model: str, messages: list[dict], schema: type[T]
) -> T:
    """Szerkezetet kényszerít a modellre, majd a választ is ellenőrzi."""
    completion = await client.chat.completions.create(
        model=model,
        messages=messages,
        # Alapértéken a látó modell magyartalan leírást és szétfolyó keresőkifejezést adott.
        temperature=0,
        response_format={
            "type": "json_schema",
            "json_schema": {
                "name": schema.__name__,
                "strict": True,
                "schema": schema.model_json_schema(),
            },
        },
    )
    try:
        return schema.model_validate_json(completion.choices[0].message.content or "")
    except ValidationError as error:
        raise InvalidModelOutput(str(error)) from error


@lru_cache(maxsize=1)
def _embedding_model():
    from fastembed import TextEmbedding
    return TextEmbedding(EMBEDDING_MODEL, cache_dir=os.getenv("FASTEMBED_CACHE_PATH"))


async def embed_texts(texts: list[str]) -> list[list[float]]:
    """Külön szálon fut, hogy a számítás ne tartsa fel a többi kérést."""
    def run():
        return [vector.tolist() for vector in _embedding_model().embed(texts)]
    return await asyncio.to_thread(run)
