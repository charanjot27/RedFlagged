# 0002: Throwaway computers run in a separate AWS account, with no role

**Status:** accepted (template supports it; the separate account is a deployment step)

**Context.** Links and coding tools are hostile by assumption. A container break-out must not
reach user data.

**Decision.** One fresh Fargate task per item, non-root, all Linux capabilities dropped except
`SYS_PTRACE` (for `strace`), **no task role**. It reads its task and writes its report and video
only through one-time presigned S3 addresses. Its subnets reach the internet only through the
logging proxy / NAT and have no route to other VPCs. In production these subnets live in a
separate AWS account (Organizations SCPs deny everything except what the task needs).

**Consequences.** A compromised task holds nothing worth stealing and can only write to its own
two upload addresses, which expire in 30 minutes. Watching from outside the container (eBPF on
the host) is the next step for tool checks, because hostile code can attack a watcher beside it.
