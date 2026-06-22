"use client";

import { useActionState } from "react";
import { Building2, LogIn, LogOut } from "lucide-react";
import { bootstrapTenantAdmin, loginController, logoutController, type WorkflowActionState } from "./actions";
import type { ControllerSession } from "@/lib/api";

type AuthPanelProps = {
  session: ControllerSession | null;
  usingDemoData: boolean;
  localSetupEnabled: boolean;
};

const initialState: WorkflowActionState = {
  status: "idle",
  message: ""
};

export function AuthPanel({ session, usingDemoData, localSetupEnabled }: AuthPanelProps) {
  const [state, loginAction, pending] = useActionState(loginController, initialState);
  const [setupState, setupAction, setupPending] = useActionState(bootstrapTenantAdmin, initialState);

  if (session) {
    return (
      <div className="tenant-box auth-box">
        <strong>Tenant</strong>
        <span className="subtle">Live tenant {session.tenantId.slice(0, 8)}</span>
        <span className="subtle">Roles: {session.roles.length > 0 ? session.roles.join(", ") : "none"}</span>
        <form action={logoutController}>
          <button className="button" title="Sign out of Redfish Controller">
            <LogOut size={16} /> Sign out
          </button>
        </form>
      </div>
    );
  }

  return (
    <div className="tenant-box auth-box">
      <strong>Tenant</strong>
      <span className="subtle">{usingDemoData ? "Demo data" : "Server identity"}</span>

      <form className="auth-form" action={loginAction}>
        <label htmlFor="login-email">Email</label>
        <input id="login-email" name="email" type="email" autoComplete="username" placeholder="operator@example.com" />
        <label htmlFor="login-tenant">Tenant</label>
        <input id="login-tenant" name="tenant" autoComplete="organization" placeholder="prod" />
        <label htmlFor="login-password">Password</label>
        <input id="login-password" name="password" type="password" autoComplete="current-password" />
        <button className="button primary" title="Sign in to live tenant" disabled={pending}>
          <LogIn size={16} /> {pending ? "Signing in" : "Sign in"}
        </button>
        {state.message ? (
          <span className="subtle" role={state.status === "error" ? "alert" : "status"}>
            {state.message}
          </span>
        ) : null}
      </form>

      {localSetupEnabled ? (
        <form className="auth-form setup-form" action={setupAction}>
          <strong>Local setup</strong>
          <label htmlFor="setup-platform-token">Platform token</label>
          <input
            id="setup-platform-token"
            name="platform_token"
            type="password"
            autoComplete="off"
            placeholder="local-kind-platform-admin-token"
          />
          <label htmlFor="setup-tenant-name">Tenant name</label>
          <input id="setup-tenant-name" name="tenant_name" placeholder="Test Tenant" />
          <label htmlFor="setup-tenant-slug">Tenant slug</label>
          <input id="setup-tenant-slug" name="tenant_slug" placeholder="test" />
          <label htmlFor="setup-display-name">Display name</label>
          <input id="setup-display-name" name="display_name" autoComplete="name" placeholder="Operator" />
          <label htmlFor="setup-email">Admin email</label>
          <input
            id="setup-email"
            name="email"
            type="email"
            autoComplete="username"
            placeholder="operator@example.com"
          />
          <label htmlFor="setup-password">Admin password</label>
          <input id="setup-password" name="password" type="password" autoComplete="new-password" />
          <button className="button" title="Create or update local test tenant" disabled={setupPending}>
            <Building2 size={16} /> {setupPending ? "Setting up" : "Setup & sign in"}
          </button>
          {setupState.message ? (
            <span className="subtle" role={setupState.status === "error" ? "alert" : "status"}>
              {setupState.message}
            </span>
          ) : null}
        </form>
      ) : null}
    </div>
  );
}
