from fastapi import APIRouter

router = APIRouter(
    prefix="/api",
    tags=["System"]
)

@router.get("/status")
async def get_status():
    return {
        "success": True,
        "message": "OMNILANG AI systems operational"
    }