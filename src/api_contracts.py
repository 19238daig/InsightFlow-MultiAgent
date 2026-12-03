"""Public web response contracts. Legacy extension fields remain serialized."""
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field
from src.schemas import SourceResolution, TaskSpec
from src.workflows.contracts import PlanSpec, NodeResult

class WorkflowNodeResponse(BaseModel):
    status: str
    attempts: list[dict[str, Any]] = Field(default_factory=list)
    result: NodeResult | None = None
    error: str | None = None
    reused_from: str | None = None
    repair_feedback: dict[str, Any] | None = None

class WorkflowResponse(BaseModel):
    graph_version: str
    task_id: str
    fingerprint: str
    plan: PlanSpec
    status: str
    started_at: str
    updated_at: str | None = None
    nodes: dict[str, WorkflowNodeResponse]
    budget: dict[str, Any] = Field(default_factory=dict)
    checkpoint_thread: str | None = None
    checkpoint_backend: str | None = None

class OpenResponse(BaseModel):
    model_config = ConfigDict(extra='allow')

class TelemetryResponse(OpenResponse):
    elapsed_seconds: float | None = None
    execution_seconds: float | None = None
    queue_seconds: float | None = None
    first_progress_seconds: float | None = None
    first_content_seconds: float | None = None
    total_tokens: int | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    usage_status: str = 'unavailable'
    model_calls: int = 0
    agents: list[str] = Field(default_factory=list)

class ObservedLatency(OpenResponse):
    count: int
    p50_seconds: float | None
    p95_seconds: float | None


class ObservedLockWait(OpenResponse):
    platform_lock_attempts: int
    process_lock_wait_seconds: float
    advisory_lock_wait_seconds: float


class ObservedNodeWait(OpenResponse):
    node_id: str | None
    attempt_id: str | None
    role: str | None
    ready_at: str | None
    started_at: str | None
    seconds: float


class ObservedDependencyNode(OpenResponse):
    node_id: str
    seconds: float


class ObservedDependencyChain(OpenResponse):
    seconds: float
    nodes: list[ObservedDependencyNode]


class ObservationRow(TelemetryResponse):
    task_id: str
    session_id: str | None = None
    category: str
    task_type: str
    channel: str
    status: str
    route: str
    route_reason: str | None
    concurrency: str
    worker_active_count: int | None
    replay_clients: int | None
    failure_stage: str | None
    error_code: str | None
    delivery_state: str | None
    delivery_seconds: float | None
    stage_seconds: dict[str, float]
    checkpoint_count: int
    cost_usd: float | None
    cost_status: str
    lock_wait: ObservedLockWait | None
    node_ready_waits: list[ObservedNodeWait]
    dependency_chain: ObservedDependencyChain | None = None
    dependency_chain_reason: str | None = None


class ObservationWaits(OpenResponse):
    lock_tasks: int
    lock_attempts: int
    process_lock_seconds: float | None
    advisory_lock_seconds: float | None
    node_ready: ObservedLatency


class ObservedPhase(OpenResponse):
    name: str
    calls: int
    seconds: float


class ObservationsResponse(OpenResponse):
    sample_count: int
    completed: int
    success_count: int
    success_latency: ObservedLatency
    terminal_latency: ObservedLatency
    p50_seconds: float | None
    p95_seconds: float | None
    statuses: dict[str, int]
    model_attempts: int
    reported_calls: int
    usage_coverage: float | None
    deterministic_count: int
    filters: dict[str, list[str]]
    waits: ObservationWaits
    phases: list[ObservedPhase]
    items: list[ObservationRow]
    scope: str


class MessageResponse(OpenResponse):
    message_id: str
    role: str
    content: str
    task_id: str | None = None
    created_at: str | None = None

class ArtifactResponse(OpenResponse):
    artifact_id: str
    task_id: str
    session_id: str
    name: str
    kind: str
    mime_type: str
    size: int
    hash: str
    downloadable: bool = True

class ReportVersionResponse(OpenResponse):
    task_id: str
    title: str = ''
    number: int | None = None
    version: str | None = None
    revision_of: dict[str, Any] | None = None
    artifacts: list[ArtifactResponse] = Field(default_factory=list)

class QuestionLogResponse(OpenResponse):
    source_resolution: SourceResolution | None = None
    task_id: str
    question: str
    status: str
    created_at: str | None = None
    telemetry: TelemetryResponse

class SessionResponse(OpenResponse):
    channel: str | None = None
    session_id: str
    title: str
    created_at: str
    messages: list[MessageResponse] = Field(default_factory=list)
    tasks: list[str] = Field(default_factory=list)
    question_logs: list[QuestionLogResponse] = Field(default_factory=list)
    report_versions: list[ReportVersionResponse] = Field(default_factory=list)

class SessionListResponse(OpenResponse):
    items: list[SessionResponse]

class TaskResultResponse(OpenResponse):
    analysis_ids: list[str] = Field(default_factory=list)
    report_ids: list[str] = Field(default_factory=list)
    final_response: str | None = None

class TaskResponse(OpenResponse):
    task_id: str
    session_id: str
    spec: TaskSpec
    status: Literal['queued','running','succeeded','failed','cancelled','interrupted','waiting_user']
    stage: str = ''
    stages: list[str] = Field(default_factory=list)
    estimate_seconds: int | None = None
    created_at: str
    updated_at: str | None = None
    final_response: str | None = None
    error: str | dict[str, Any] | None = None
    result: TaskResultResponse | None = None
    telemetry: TelemetryResponse | None = None
    workflow: WorkflowResponse | None = None
    source_resolution: SourceResolution | None = None

class AcceptedTaskResponse(OpenResponse):
    task_id: str
    status: str
    session_id: str | None = None
    message_id: str | None = None

class ArtifactListResponse(OpenResponse):
    items: list[ArtifactResponse]

class FileResponseModel(OpenResponse):
    file_id: str
    name: str
    size: int
    source: str
    session_id: str | None = None
    relative_path: str = ''
    profile_status: str | None = None
    profile_error: str | dict[str, Any] | None = None
    profile_task_id: str | None = None
    profile: dict[str, Any] | None = None
    profiles: list[dict[str, Any]] = Field(default_factory=list)

class FileListResponse(OpenResponse):
    items: list[FileResponseModel]

class EventPageResponse(OpenResponse):
    items: list[dict[str, Any]]
    cursor: int

class QueryColumnResponse(OpenResponse):
    name: str
    data_type: str | None = None

class DatabasePreviewResponse(OpenResponse):
    columns: list[QueryColumnResponse]
    preview: list[dict[str, Any]]
    row_count: int
