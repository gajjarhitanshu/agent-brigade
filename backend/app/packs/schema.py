from pydantic import BaseModel, Field, field_validator, model_validator


class RoleSpec(BaseModel):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    prompt: str = Field(min_length=1)
    tools: list[str] = []
    model: str = "waiter"  # a role name in config/models.yaml
    token_budget: int = Field(gt=0)


class Pack(BaseModel):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    name: str
    goal: str
    inputs: list[str] = []
    max_waiters: int = Field(gt=0)
    roles: list[RoleSpec] = Field(min_length=1)
    review_checklist: list[str] = Field(min_length=1)
    output_template: str
    require_citations: bool = False  # final answer must cite retrieved chunks; plan must use kb_search
    cite_every_claim: bool = False   # code rejects any statement (8+ words) that carries no valid [chunk:] citation
    no_assumptions: bool = False     # reject answers that admit resting on an assumption ("is assumed to be")
    ground_tool_inputs: bool = False  # date_calc dates and calculator figures must appear in the retrieved clauses
    disclaimer: str = ""            # shown at the end of every answer and export of this pack
    allow_not_found: bool = False    # an answer saying NOT FOUND IN THE DOCUMENTS may have no citation (nothing exists to cite)
    verify_quotes: bool = False      # every "quoted" passage [chunk:id] must appear word for word in that chunk

    @field_validator("review_checklist")
    @classmethod
    def _unique_checks(cls, v: list[str]) -> list[str]:
        if len(set(v)) != len(v):
            raise ValueError("duplicate review_checklist items")
        return v

    @model_validator(mode="after")
    def _unique_roles(self) -> "Pack":
        ids = [r.id for r in self.roles]
        dupes = {i for i in ids if ids.count(i) > 1}
        if dupes:
            raise ValueError(f"duplicate role ids: {sorted(dupes)}")
        return self

    def role(self, role_id: str) -> RoleSpec:
        return next(r for r in self.roles if r.id == role_id)
