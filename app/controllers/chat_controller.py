from fastapi import APIRouter, Depends

from app.dependencies import get_chat_service
from app.dto.chat_dto import ChatRequest, ChatResponse
from app.services.chat_service import ChatService

router = APIRouter(prefix="/api/v1", tags=["chatbot"])


@router.post("/chat", response_model=ChatResponse, summary="Ask a question about your BigQuery data")
def chat(body: ChatRequest, service: ChatService = Depends(get_chat_service)) -> ChatResponse:
    return service.ask(body)
