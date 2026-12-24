from fastapi import APIRouter, Depends
from supabase import Client

from services.notification_service import (
    list_user_notifications,
    mark_notification_as_read,
)


def create_notifications_router(supabase: Client, get_current_user) -> APIRouter:
    router = APIRouter(prefix="/api/notifications", tags=["notifications"])

    @router.get("")
    def get_notifications(current_user: dict = Depends(get_current_user)):
        return list_user_notifications(supabase, current_user["id"])

    @router.patch("/{notification_id}/read")
    def read_notification(
        notification_id: str,
        current_user: dict = Depends(get_current_user),
    ):
        return mark_notification_as_read(supabase, current_user["id"], notification_id)

    return router
