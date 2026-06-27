from agents.model_settings import ModelSettings, Reasoning
from pydantic import BaseModel


class AgentConfig(BaseModel):
    """Configuration for a single agent stage.

    instructions_key and input_key are paths relative to ``app/ai/prompts/templates/``
    (the default root used by ``PromptLoader``).
    """

    model: str
    model_settings: ModelSettings
    instructions_key: str
    input_key: str


# Working example — pair with AgentFactory.build_* and matching Jinja templates.
ECHO_AGENT_CONFIG = AgentConfig(
    model="gpt-5.4-nano",
    model_settings=ModelSettings(
        reasoning=Reasoning(effort="none"),
        verbosity="low",
    ),
    instructions_key="echo/system.j2",
    input_key="echo/user.j2",
)

# Extraction agent — structured BillingRecord/FlaggedRecord output over a billing PDF.
# Model is overridable at build time (the service passes settings.OPENAI_MODEL); keep it in
# the gpt-5.4 family and never a "-pro" variant.
EXTRACTION_AGENT_CONFIG = AgentConfig(
    model="gpt-5.4-mini",
    model_settings=ModelSettings(
        reasoning=Reasoning(effort="medium"),
        verbosity="low",
    ),
    instructions_key="extraction/system.j2",
    input_key="extraction/user.j2",
)

# Add further AgentConfig constants here for additional agents.
