"""The eight-role Chimera digital research team."""
from .librarian import LibrarianAgent
from .cartographer import CartographerAgent
from .analyst import AnalystAgent
from .communicator import CommunicatorAgent
from .reviewer import ReviewerAgent
from .auditor import AuditorAgent
from .nasa_data_sources import NASADataSourceManager
from .orchestrator import OrchestratorAgent

__all__ = [
    'LibrarianAgent',
    'CartographerAgent',
    'AnalystAgent',
    'CommunicatorAgent',
    'ReviewerAgent',
    'AuditorAgent',
    'NASADataSourceManager',
    'OrchestratorAgent'
]
