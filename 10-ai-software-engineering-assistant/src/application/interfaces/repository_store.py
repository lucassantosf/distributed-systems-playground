"""
Contrato: RepositoryStore

Define como persistir e consultar metadados de repositórios.
O Use Case depende desta abstração — nunca do SQLAlchemy diretamente.

Implementação concreta: infrastructure/persistence/pg_repository_store.py

Nota de nomenclatura: o nome 'RepositoryStore' é intencional para evitar
'RepositoryRepository' (padrão Repository aplicado à entidade Repository),
que causaria confusão de leitura.
"""

from abc import ABC, abstractmethod
from uuid import UUID

from src.domain.entities.repository import Repository, RepositoryStatus


class RepositoryStore(ABC):
    @abstractmethod
    def save(self, repository: Repository) -> Repository:
        """
        Persiste um novo repositório e retorna a entidade salva.

        Args:
            repository: Entidade de domínio Repository a ser persistida.

        Returns:
            O mesmo Repository com quaisquer campos gerados pelo banco (ex: timestamps).
        """
        ...

    @abstractmethod
    def get_by_id(self, repo_id: UUID) -> Repository | None:
        """
        Busca um repositório pelo seu ID.

        Args:
            repo_id: UUID do repositório.

        Returns:
            Entidade Repository se encontrada, None caso contrário.
        """
        ...

    @abstractmethod
    def get_by_github_url(self, github_url: str) -> Repository | None:
        """
        Busca um repositório pela sua URL do GitHub.

        Args:
            github_url: URL pública do repositório.

        Returns:
            Entidade Repository se encontrada, None caso contrário.
        """
        ...

    @abstractmethod
    def update_status(self, repo_id: UUID, status: RepositoryStatus) -> None:
        """
        Atualiza o status de um repositório.

        Args:
            repo_id: UUID do repositório a ser atualizado.
            status:  Novo status (RepositoryStatus.INDEXING, READY, ERROR, etc.).
        """
        ...

    @abstractmethod
    def list_all(self) -> list[Repository]:
        """
        Retorna todos os repositórios cadastrados, ordenados pelo mais recente.
        """
        ...

    @abstractmethod
    def delete(self, repo_id: UUID) -> bool:
        """
        Remove um repositório e seus dados associados (chunks, conversas, etc).
        Retorna True se removido, False se não encontrado.
        """
        ...

