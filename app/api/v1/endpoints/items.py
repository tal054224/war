from typing import Any, List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.models.item import Item as ItemModel
from app.schemas.item import Item, ItemCreate, ItemUpdate

router = APIRouter()


@router.post("", response_model=Item, status_code=status.HTTP_201_CREATED)
def create_item(item_in: ItemCreate, db: Session = Depends(get_db)) -> Any:
    """
    Create a new item.
    """
    db_item = ItemModel(title=item_in.title, description=item_in.description)
    db.add(db_item)
    db.commit()
    db.refresh(db_item)
    return db_item


@router.get("", response_model=List[Item])
def read_items(db: Session = Depends(get_db), skip: int = 0, limit: int = 100) -> Any:
    """
    Retrieve items list with pagination.
    """
    query = select(ItemModel).offset(skip).limit(limit)
    result = db.execute(query)
    return result.scalars().all()


@router.get("/{id}", response_model=Item)
def read_item(id: int, db: Session = Depends(get_db)) -> Any:
    """
    Get item by ID.
    """
    query = select(ItemModel).where(ItemModel.id == id)
    db_item = db.execute(query).scalar_one_or_none()
    if not db_item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Item not found",
        )
    return db_item


@router.put("/{id}", response_model=Item)
def update_item(id: int, item_in: ItemUpdate, db: Session = Depends(get_db)) -> Any:
    """
    Update an item.
    """
    query = select(ItemModel).where(ItemModel.id == id)
    db_item = db.execute(query).scalar_one_or_none()
    if not db_item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Item not found",
        )
    
    # Dump update data ignoring unset fields
    update_data = item_in.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(db_item, field, value)
        
    db.add(db_item)
    db.commit()
    db.refresh(db_item)
    return db_item


@router.delete("/{id}", response_model=Item)
def delete_item(id: int, db: Session = Depends(get_db)) -> Any:
    """
    Delete an item.
    """
    query = select(ItemModel).where(ItemModel.id == id)
    db_item = db.execute(query).scalar_one_or_none()
    if not db_item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Item not found",
        )
    db.delete(db_item)
    db.commit()
    return db_item
