"""The provider side of a model run. The only place in evals that imports a provider SDK. The key or sign-in comes from
the founder's machine (`ant auth login` or ANTHROPIC_API_KEY), never from the repo or the config file."""
from services.gateway.router import ProviderNotReached, ProviderResponse, TransportFailure

from .run import ModelRunError

TIMEOUT_S = 60.0
SETUP = ("run `pip install -r services/studio/requirements-ai.txt`, then `ant auth login` "
         "(or set ANTHROPIC_API_KEY)")


def transport(client, sdk, effort):
    """The router's provider adapter, with the error mapping `TransportFailure` describes."""
    def send(route, request, _ctx):
        extra = {"output_config": {"effort": effort}} if effort else {}
        try:
            r = client.messages.create(
                model=route.model_id, max_tokens=request.max_output_tokens, system=request.payload["system"],
                messages=[{"role": "user", "content": request.payload["user"]}], **extra)
        except sdk.RateLimitError as e:  # answered before the request was accepted
            raise ProviderNotReached("rate limited") from e
        except (sdk.APIConnectionError, sdk.InternalServerError) as e:
            raise TransportFailure("provider unavailable") from e
        u = r.usage
        cached = u.cache_read_input_tokens or 0
        text = "".join(b.text for b in r.content if b.type == "text")
        return ProviderResponse(output=text if r.stop_reason == "end_turn" else None, model_id=r.model,
                                input_tokens=u.input_tokens + cached + (u.cache_creation_input_tokens or 0),
                                output_tokens=u.output_tokens, cached_tokens=cached)
    return send


def connect(config):
    """A ready transport. The sign-in check asks for the model's details only: no call is billed and no text sent."""
    try:
        import anthropic
    except ImportError:
        raise ModelRunError(f"The provider library is not installed: {SETUP}.") from None
    try:
        client = anthropic.Anthropic(max_retries=0, timeout=TIMEOUT_S)
        client.models.retrieve(config["model"])
    except Exception as e:  # noqa: BLE001 - the type only: a message could hold request details
        raise ModelRunError(f"Sign-in or connection failed ({type(e).__name__}): {SETUP}.") from None
    return transport(client, anthropic, config["effort"])
