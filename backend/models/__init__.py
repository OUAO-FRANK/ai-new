# 数据模型层：按领域拆分到各子模块，此处统一 re-export 对外暴露。
# 各模型按阶段迁移，逐步从 JSON 文件存储切到数据库。

from backend.models.agent_execution import AgentExecution
from backend.models import product_access  # noqa: F401  注册目录与授权表
from backend.models.answer_feedback import AnswerFeedback
from backend.models.conversation import Conversation, Message, TriedStep
from backend.models.knowledge import KnowledgeDoc, KnowledgeIngestLease, KnowledgeIngestJournal
from backend.models.order import Order, Product
from backend.models.support_knowledge import SupportKnowledgeDraft
from backend.models.ticket import Ticket
from backend.models.user import Session, User

__all__ = [
    "AgentExecution",
    "AnswerFeedback",
    "Conversation",
    "KnowledgeDoc",
    "KnowledgeIngestLease",
    "KnowledgeIngestJournal",
    "Message",
    "Order",
    "Product",
    "Session",
    "SupportKnowledgeDraft",
    "Ticket",
    "TriedStep",
    "User",
]
