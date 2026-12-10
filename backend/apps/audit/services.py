from apps.audit.models import AuditEvent

# Only these metadata keys are persisted; anything else (passwords, tokens,
# cookies, request payloads) is silently dropped.
METADATA_ALLOWLIST = frozenset({
    "role",
    "previous_role",
    "is_active",
    "previous_is_active",
    "fields",
    "permission",
    "method",
    "sessions_revoked",
    "area",
    "number",
    "previous_number",
    "added",
    "changed",
    "removed",
    "reason",
    "reconnect",
    "from_status",
    "to_status",
    "reason_code",
    "forced_reasons",
})


def record_event(*, actor, tenant, action, target_type="", target_id="", metadata=None,
                 result=AuditEvent.Result.SUCCESS):
    clean = {k: v for k, v in (metadata or {}).items() if k in METADATA_ALLOWLIST}
    return AuditEvent.objects.create(
        restaurant=tenant,
        actor=actor,
        action=action,
        result=result,
        target_type=target_type,
        target_id="" if target_id in (None, "") else str(target_id),
        metadata=clean,
    )
