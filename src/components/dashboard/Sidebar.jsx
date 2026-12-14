
import { useEffect } from "react";
import { useNavigate } from "react-router-dom";
import { authApi } from "../../services/api";
import { clearAuthSession } from "../../utils/auth";

import {
  LayoutDashboard,
  Languages,
  Camera,
  Mic,
  MessagesSquare,
  Image,
  FileText,
  History,
  BookOpen,
  Settings,
  PanelLeftClose,
  PanelLeftOpen,
  Sparkles,
  ArrowUpRight,
  LogOut,
  X,
  ChevronRight,
  Activity,
  BarChart3,
} from "lucide-react";

const navigation = [
  {
    label: "WORKSPACE",
    items: [
      { id: "overview", title: "Overview", icon: LayoutDashboard },
      { id: "translate", title: "Text Translation", icon: Languages },
      { id: "camera", title: "Live Camera", icon: Camera },
      { id: "image", title: "Image Translation", icon: Image },
      { id: "documents", title: "Documents", icon: FileText },
      { id: "evaluation", title: "Model Evaluation", icon: BarChart3 },
    ],
  },
  {
    label: "VOICE TRANSLATION",
    items: [
      { id: "voice", title: "Voice Translation", icon: Mic },
      { id: "live-conversation", title: "Live Conversation", icon: MessagesSquare },
    ],
  },
  {
    label: "PERSONAL",
    items: [
      { id: "history", title: "Translation History", icon: History },
      { id: "glossary", title: "My Glossary", icon: BookOpen },
      { id: "settings", title: "Settings", icon: Settings },
    ],
  },
];

export default function Sidebar({
  activePage,
  setActivePage,
  collapsed,
  setCollapsed,
  mobileOpen,
  setMobileOpen,
  user,
}) {
  const navigate = useNavigate();
  const isCollapsed = collapsed && !mobileOpen;

  useEffect(() => {
    if (!mobileOpen) return;

    const handleKeyDown = (event) => {
      if (event.key === "Escape") {
        setMobileOpen(false);
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [mobileOpen, setMobileOpen]);

  const selectPage = (id) => {
    setActivePage(id);
    setMobileOpen(false);
  };

  const handleLogout = async () => {
    try {
      await authApi.logout();
    } catch {
      // Ignore network errors when clearing local session
    } finally {
      clearAuthSession();
      navigate("/login", { replace: true });
    }
  };

  const displayName = user?.full_name || "My Account";
  const displayInitial = displayName.trim().charAt(0).toUpperCase() || "O";

  return (
    <>
      {mobileOpen && (
        <button
          className="sidebar-backdrop"
          aria-label="Close menu"
          onClick={() => setMobileOpen(false)}
        />
      )}

      <aside
        className={[
          "dashboard-sidebar",
          "omni-sidebar",
          isCollapsed ? "sidebar-collapsed" : "",
          mobileOpen ? "sidebar-mobile-open" : "",
        ]
          .filter(Boolean)
          .join(" ")}
      >
        {/* BRAND */}
        <div className="sidebar-brand omni-brand">
          <div className="omni-brand-symbol">
            <img src="/omni-logo.svg" alt="OMNILANG" />
          </div>

          {!isCollapsed && (
            <div className="omni-brand-name">
              <strong>OMNI<span>LANG</span></strong>
              <small>LANGUAGE INTELLIGENCE</small>
            </div>
          )}

          <button
            className="sidebar-collapse"
            type="button"
            onClick={() => setCollapsed(!collapsed)}
            aria-label="Toggle sidebar"
            title="Toggle sidebar"
          >
            {isCollapsed ? (
              <PanelLeftOpen size={17} />
            ) : (
              <PanelLeftClose size={17} />
            )}
          </button>

          <button
            className="omni-mobile-close"
            type="button"
            onClick={() => setMobileOpen(false)}
            aria-label="Close menu"
          >
            <X size={19} />
          </button>
        </div>

        {/* WORKSPACE */}
        <div className="sidebar-workspace omni-workspace">
          <div className="workspace-avatar">
            <Activity size={20} />
          </div>

          {!isCollapsed && (
            <div className="omni-workspace-info">
              <strong>Personal Workspace</strong>
              <span>
                <i className="omni-online-dot" />
                Free workspace
              </span>
            </div>
          )}

          {!isCollapsed && (
            <ChevronRight className="workspace-chevron" size={15} />
          )}
        </div>

        {/* NAVIGATION */}
        <div className="sidebar-navigation omni-navigation">
          {navigation.map((group) => (
            <div className="nav-group" key={group.label}>
              {!isCollapsed && (
                <p className="nav-group-label">{group.label}</p>
              )}

              {group.items.map((item) => {
                const Icon = item.icon;
                const isActive = activePage === item.id;

                return (
                  <button
                    key={item.id}
                    type="button"
                    title={isCollapsed ? item.title : ""}
                    aria-current={isActive ? "page" : undefined}
                    className={`sidebar-link omni-nav-link ${
                      isActive ? "active" : ""
                    }`}
                    onClick={() => selectPage(item.id)}
                  >
                    <span className="omni-nav-icon">
                      <Icon size={19} strokeWidth={1.8} />
                    </span>

                    {!isCollapsed && (
                      <>
                        <span className="omni-nav-text">{item.title}</span>
                        {isActive && (
                          <span className="omni-nav-indicator" />
                        )}
                      </>
                    )}
                  </button>
                );
              })}
            </div>
          ))}
        </div>

        {/* BOTTOM SECTION */}
        <div className="sidebar-bottom omni-sidebar-bottom">
          <div className="sidebar-upgrade omni-upgrade">
            <div className="omni-upgrade-icon">
              <Sparkles size={19} />
            </div>

            {!isCollapsed && (
              <div className="omni-upgrade-content">
                <span className="omni-mini-label">INTELLIGENCE</span>
                <strong>More with OMNILANG</strong>
                <p>Discover the future of communication.</p>

                <button type="button" onClick={() => selectPage("overview")}>
                  Explore workspace
                  <ArrowUpRight size={14} />
                </button>
              </div>
            )}
          </div>

          {/* PROFILE */}
          <button
            className="sidebar-profile omni-profile"
            type="button"
            onClick={() => selectPage("settings")}
            title={isCollapsed ? displayName : ""}
          >
            <div className="profile-avatar">{displayInitial}</div>

            {!isCollapsed && (
              <>
                <div className="profile-details">
                  <strong>{displayName}</strong>
                  <span>{user?.email || "Personal workspace"}</span>
                </div>
                <Settings size={16} className="omni-profile-settings" />
              </>
            )}
          </button>

          {/* LOGOUT */}
          <button
            className="sidebar-link logout-button omni-logout"
            type="button"
            onClick={handleLogout}
            title={isCollapsed ? "Log out" : ""}
          >
            <LogOut size={18} strokeWidth={1.8} />
            {!isCollapsed && <span>Log out</span>}
          </button>
        </div>
      </aside>
    </>
  );
}
