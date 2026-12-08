import { useState } from "react";
import { ConnectionStatus } from "./ConnectionStatus";
import {
  BrandLogoIcon,
  ChatIcon,
  CloseIcon,
  InfoIcon,
  LogsIcon,
  MenuIcon,
  PlusIcon,
  ShieldCheckIcon,
  SidebarToggleIcon,
} from "./Icons";
import { ThemeToggle } from "./ThemeToggle";

export function AppShell({
  activeTab,
  onSelectTab,
  isOnline,
  theme,
  onToggleTheme,
  onNewChat,
  showNewChat = false,
  language = "en",
  onChangeLanguage,
  copy,
  children,
}) {
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false);

  // Patient navigation contains ONLY patient-relevant items (never Staff Logs)
  const navItems = [
    { id: "chat", label: copy?.navChat || "Chat", Icon: ChatIcon },
    { id: "appointments", label: copy?.navAppointments || "My Appointments", Icon: LogsIcon },
    { id: "about", label: copy?.navAbout || "Help & Info", Icon: InfoIcon },
  ];

  const handleNavClick = (id) => {
    onSelectTab(id);
    setMobileDrawerOpen(false);
  };

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-left">
          <button
            type="button"
            className="icon-btn mobile-only"
            onClick={() => setMobileDrawerOpen(true)}
            aria-label="Open navigation menu"
          >
            <MenuIcon size={19} />
          </button>

          <button
            type="button"
            className="icon-btn desktop-only"
            onClick={() => setSidebarCollapsed((prev) => !prev)}
            aria-label={sidebarCollapsed ? "Expand navigation" : "Collapse navigation"}
            title={sidebarCollapsed ? "Expand navigation" : "Collapse navigation"}
          >
            <SidebarToggleIcon size={18} />
          </button>

          <div className="brand-mark" aria-hidden="true">
            <BrandLogoIcon size={16} />
          </div>
          <h1 className="brand-name">CareRoute</h1>
        </div>

        <div className="topbar-right">
          {showNewChat && activeTab === "chat" && (
            <button
              type="button"
              className="btn-secondary"
              onClick={onNewChat}
              title="Start a new conversation"
            >
              <PlusIcon size={14} />
              <span>New Chat</span>
            </button>
          )}

          <ConnectionStatus isOnline={isOnline} />

          <select
            aria-label="Language"
            className="lang-select"
            value={language}
            onChange={(e) => onChangeLanguage(e.target.value)}
          >
            <option value="en">EN</option>
            <option value="hi">हिं</option>
          </select>

          <ThemeToggle theme={theme} onToggle={onToggleTheme} />
        </div>
      </header>

      <div className="workspace-body">
        <aside
          className={`sidebar ${sidebarCollapsed ? "collapsed" : ""}`}
          aria-label="Patient Navigation"
        >
          <nav className="nav-list">
            {navItems.map(({ id, label, Icon }) => (
              <button
                key={id}
                type="button"
                className={`nav-item ${activeTab === id ? "active" : ""}`}
                onClick={() => handleNavClick(id)}
              >
                <Icon size={17} />
                <span>{label}</span>
              </button>
            ))}
          </nav>

          <div className="privacy-footer">
            <ShieldCheckIcon size={16} />
            <span>{copy?.privacyBadge || "Your privacy is protected"}</span>
          </div>
        </aside>

        <main className="main-workspace">{children}</main>
      </div>

      {mobileDrawerOpen && (
        <div
          className="sheet-backdrop"
          role="dialog"
          aria-modal="true"
          aria-label="Navigation Menu"
          onClick={() => setMobileDrawerOpen(false)}
        >
          <div className="sheet-panel" onClick={(e) => e.stopPropagation()}>
            <div>
              <div
                style={{
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  marginBottom: "1rem",
                }}
              >
                <strong>CareRoute</strong>
                <button
                  type="button"
                  className="icon-btn"
                  onClick={() => setMobileDrawerOpen(false)}
                  aria-label="Close navigation menu"
                >
                  <CloseIcon size={18} />
                </button>
              </div>

              <nav className="nav-list" aria-label="Mobile Navigation">
                {navItems.map(({ id, label, Icon }) => (
                  <button
                    key={id}
                    type="button"
                    className={`nav-item ${activeTab === id ? "active" : ""}`}
                    onClick={() => handleNavClick(id)}
                  >
                    <Icon size={17} />
                    <span>{label}</span>
                  </button>
                ))}
              </nav>
            </div>

            <div className="privacy-footer">
              <ShieldCheckIcon size={16} />
              <span>{copy?.privacyBadge || "Your privacy is protected"}</span>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
