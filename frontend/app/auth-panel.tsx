"use client";

import { useActionState } from "react";
import { LogIn, LogOut } from "lucide-react";
import { loginController, logoutController, type WorkflowActionState } from "./actions";
import type { ControllerSession } from "@/lib/api";

type AuthPanelProps = {
  session: ControllerSession | null;
  usingDemoData: boolean;
};

const initialState: WorkflowActionState = {
  status: "idle",
  message: ""
};

export function AuthPanel({ session, usingDemoData }: AuthPanelProps) {
  const [state, loginAction, pending] = useActionState(loginController, initialState);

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
    <form className="tenant-box auth-box" action={loginAction}>
      <strong>Tenant</strong>
      <span className="subtle">{usingDemoData ? "Demo data" : "Server identity"}</span>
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
  );
}
