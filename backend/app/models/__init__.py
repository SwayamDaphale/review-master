"""Domain models export package."""

from app.db.base import Base
from app.models.attribute import AttributeDefinition, VariantAttributeValue
from app.models.auth_session import AuthSession
from app.models.capture import TemporaryCapture
from app.models.category import Category
from app.models.chat import ChatConversation, ChatMessage
from app.models.comparison import ComparisonItem, ComparisonSession
from app.models.correction import CatalogCorrection
from app.models.evaluation import (
    Evaluation,
    EvaluationModel,
    EvaluationModelVersion,
    ParameterResult,
)
from app.models.evidence import Evidence, EvidenceVersion
from app.models.evidence_quality import EvidenceConflict, EvidenceVerificationHistory
from app.models.extraction import ExtractionRecord, IngestionJob
from app.models.identity import Role, User, user_roles
from app.models.identity_mapping import ExternalIdentityMapping, IdentityReviewQueue
from app.models.job import Job
from app.models.listing import MarketplaceListing
from app.models.marketplace import Marketplace
from app.models.offer import PriceRecord, SellerOffer
from app.models.operation import AuditLog, ImportToken
from app.models.product import Product
from app.models.product_family import ProductFamily
from app.models.recommendation import Recommendation
from app.models.review_intelligence import (
    ReviewAnalysis,
    ReviewAspectOpinion,
    ReviewProCon,
    ReviewSummary,
)
from app.models.unit import UnitDefinition
from app.models.variant import Variant, compute_config_hash

__all__ = [
    "AttributeDefinition",
    "AuditLog",
    "AuthSession",
    "Base",
    "CatalogCorrection",
    "Category",
    "ChatConversation",
    "ChatMessage",
    "ComparisonItem",
    "ComparisonSession",
    "Evaluation",
    "EvaluationModel",
    "EvaluationModelVersion",
    "Evidence",
    "EvidenceConflict",
    "EvidenceVerificationHistory",
    "EvidenceVersion",
    "ExternalIdentityMapping",
    "ExtractionRecord",
    "IdentityReviewQueue",
    "ImportToken",
    "IngestionJob",
    "Job",
    "Marketplace",
    "MarketplaceListing",
    "ParameterResult",
    "PriceRecord",
    "Product",
    "ProductFamily",
    "Recommendation",
    "ReviewAnalysis",
    "ReviewAspectOpinion",
    "ReviewProCon",
    "ReviewSummary",
    "Role",
    "SellerOffer",
    "TemporaryCapture",
    "UnitDefinition",
    "User",
    "Variant",
    "VariantAttributeValue",
    "compute_config_hash",
    "user_roles",
]
