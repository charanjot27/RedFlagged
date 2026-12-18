// Red Flagged secret guard: what the AI agent may reach. Anything not permitted is denied.

// Websites the agent may connect to (through the egress proxy).
permit (principal == Agent::"agent", action == Action::"connect", resource)
when {
  resource == Host::"api.anthropic.com" ||
  resource == Host::"registry.npmjs.org" ||
  resource == Host::"pypi.org" ||
  resource == Host::"files.pythonhosted.org"
};

// Files copied into the agent's workspace: everything except secrets.
permit (principal == Agent::"agent", action == Action::"read", resource);

forbid (principal, action == Action::"read", resource)
when {
  resource == File::".env" ||
  resource == File::".env.local" ||
  resource == File::".env.production"
};
