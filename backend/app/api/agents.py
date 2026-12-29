"""Casillas de los agentes."""

from fastapi import APIRouter

from app.api.dependencies import ServicesDep
from app.api.errors import error_responses
from app.api.schemas.agents import AgentRequest, AgentsResponse
from app.api.telegram import current_telegram
from app.api.views import auto_agent, ict_agent, patterns_agent, strategy_agents, zones_agent
from app.domain.models import AGENT_NAMES
from app.services.errors import NotFoundError

router = APIRouter(prefix="/agents", tags=["agentes"])


@router.put("/{name}", responses=error_responses(404))
async def set_agent(name: str, body: AgentRequest, services: ServicesDep) -> AgentsResponse:
    """`name`: patterns, zones, ict, una de las de YouTube (caja, apertura935, rsi_soporte, ema_pullback, ema_pivotes),
    auto o telegram. Al activarlo, solo abre lo que aparezca desde entonces."""
    agent = next((agent for agent in AGENT_NAMES if agent == name), None)
    if agent is None:
        raise NotFoundError(f"Agente desconocido: {name}")
    agents = services.agents
    agents.set_enabled(agent, body.enabled)
    enabled, rules = agents.settings.enabled, agents.rules
    return AgentsResponse(
        telegram=current_telegram(services),
        zones_agent=zones_agent(services.page.zones_agent(), enabled["zones"], rules),
        ict_agent=ict_agent(services.books, enabled["ict"], rules),
        strategy_agents=strategy_agents(services.books, enabled, rules),
        auto_agent=auto_agent(enabled["auto"], rules),
        patterns_agent=patterns_agent(enabled["patterns"]),
    )
