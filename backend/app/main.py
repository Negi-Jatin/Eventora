from fastapi import FastAPI


def create_app() -> FastAPI:
    return FastAPI(title="Event Ticket Booking API")


app = create_app()
