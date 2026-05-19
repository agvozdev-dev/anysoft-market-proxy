import uuid

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

REQUEST_ID_HEADER = "X-Request-ID"


class RequestIdMiddleware(BaseHTTPMiddleware):
    """Middleware для сквозной идентификации запросов через заголовок X-Request-ID.

    Если клиент передаёт заголовок X-Request-ID — он используется как есть,
    иначе генерируется новый UUID4. Идентификатор сохраняется в request.state.request_id
    и проставляется в заголовок ответа.
    """

    async def dispatch(self, request: Request, call_next) -> Response:
        """Извлечь или сгенерировать request_id, прокинуть его через state и ответ."""
        request_id = request.headers.get(REQUEST_ID_HEADER) or str(uuid.uuid4())
        request.state.request_id = request_id

        response = await call_next(request)
        response.headers[REQUEST_ID_HEADER] = request_id
        return response
