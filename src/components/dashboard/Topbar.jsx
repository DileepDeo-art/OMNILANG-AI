
import { useState } from "react";
import {
  Menu,
  Search,
  Bell,
  ChevronRight,
  Command,
  Sparkles,
  Activity,
} from "lucide-react";

const pageNames = {
  overview: "Overview",
  translate: "Text Translation",
  camera: "Live Camera",
  voice: "Voice Translation",
  "live-conversation": "Live Conversation",
  image: "Image Translation",
  documents: "Documents",
  evaluation: "Model Evaluation",
  history: "Translation History",
  glossary: "My Glossary",
  settings: "Settings",
};

export default function Topbar({
  activePage,
  mobileOpen,
  setMobileOpen,
  user,
  backendStatus,
}) {
  const [searchValue, setSearchValue] = useState("");
  const userInitial =
    (user?.full_name || "O").trim().charAt(0).toUpperCase() || "O";

  return (
    <header className="dashboard-topbar omni-topbar">
      <div className="topbar-left">
        <button
          type="button"
          className="mobile-sidebar-toggle"
          onClick={() => setMobileOpen(true)}
          aria-label="Open menu"
          aria-expanded={mobileOpen}
        >
          <Menu size={21} />
        </button>

        <div className="breadcrumb omni-breadcrumb">
          <span>OMNILANG</span>
          <ChevronRight size={14} />
          <strong>{pageNames[activePage] || "Overview"}</strong>
        </div>
      </div>

      <div className="topbar-right omni-topbar-right">
        {/* SYSTEM STATUS */}
        <div className="omni-system-status">
          <span className="omni-status-light" />
          <Activity size={14} />
          <span>{backendStatus === "offline" ? "BACKEND OFFLINE" : "SYSTEM ONLINE"}</span>
        </div>

        {/* SEARCH */}
        <div className="topbar-search omni-search">
          <Search size={17} />

          <input
            type="search"
            placeholder="Search workspace..."
            value={searchValue}
            onChange={(e) => setSearchValue(e.target.value)}
            aria-label="Search workspace"
          />

          <kbd>
            <Command size={11} /> K
          </kbd>
        </div>

        {/* NOTIFICATIONS */}
        <button
          type="button"
          className="notification-button omni-notification"
          aria-label="Notifications"
          title="Notifications"
        >
          <Bell size={18} />
          <span className="notification-dot" />
        </button>

        {/* AI STATUS */}
        <div className="omni-topbar-ai" title="OMNILANG Intelligence">
          <Sparkles size={17} />
        </div>

        {/* PROFILE */}
        <div className="topbar-avatar omni-topbar-avatar">{userInitial}</div>
      </div>
    </header>
  );
}
