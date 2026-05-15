import uuid
import time
from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from logging_config import request_id_var, get_logger

logger = get_logger(__name__)

class RequestIDMiddleware(BaseHTTPMiddleware):
    """Middleware to add request ID for correlation"""
    
    async def dispatch(self, request: Request, call_next):
                                    
        request_id = str(uuid.uuid4())
        request_id_var.set(request_id)
        
                              
        request.state.request_id = request_id
        
                           
        start_time = time.time()
        logger.info(
            f"Request started: {request.method} {request.url.path}",
            extra={
                'extra_fields': {
                    'method': request.method,
                    'path': request.url.path,
                    'query_params': str(request.query_params),
                    'client_ip': request.client.host if request.client else None,
                    'user_agent': request.headers.get('user-agent'),
                    'start_time': start_time
                }
            }
        )
        
                         
        try:
            response = await call_next(request)
            
                                    
            process_time = time.time() - start_time
            logger.info(
                f"Request completed: {request.method} {request.url.path}",
                extra={
                    'extra_fields': {
                        'method': request.method,
                        'path': request.url.path,
                        'status_code': response.status_code,
                        'process_time': round(process_time, 4),
                        'end_time': time.time()
                    }
                }
            )
            
                                                
            response.headers["X-Request-ID"] = request_id
            
            return response
            
        except Exception as e:
                               
            process_time = time.time() - start_time
            logger.error(
                f"Request failed: {request.method} {request.url.path}",
                extra={
                    'extra_fields': {
                        'method': request.method,
                        'path': request.url.path,
                        'error': str(e),
                        'process_time': round(process_time, 4),
                        'end_time': time.time()
                    }
                },
                exc_info=True
            )
            raise
