from pydantic import BaseModel, ConfigDict


# Shared properties
class ItemBase(BaseModel):
    title: str
    description: str | None = None


# Properties to receive on item creation
class ItemCreate(ItemBase):
    pass


# Properties to receive on item update
class ItemUpdate(ItemBase):
    title: str | None = None


# Properties shared by models stored in DB
class ItemInDBBase(ItemBase):
    id: int

    model_config = ConfigDict(from_attributes=True)


# Properties to return to client
class Item(ItemInDBBase):
    pass
