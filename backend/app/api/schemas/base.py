from pydantic import BaseModel, ConfigDict


class ApiModel(BaseModel):
    """Se puede crear a partir de un objeto del programa con los mismos atributos."""

    model_config = ConfigDict(from_attributes=True)
