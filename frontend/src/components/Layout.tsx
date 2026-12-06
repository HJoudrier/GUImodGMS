// Cadre de l'application : barre latérale de navigation et zone de contenu.

import { NavLink, Outlet } from "react-router-dom";
import { Boxes, Layers, Moon, Play, Sun, Zap, LayoutDashboard } from "lucide-react";
import { useStudy } from "../api/hooks";
import { useTheme } from "../lib/theme";

export function Layout() {
  const { data: study } = useStudy();
  const { theme, toggleTheme } = useTheme();
  const hasUnassigned = (study?.parameters ?? []).some((p) => p.component_name === null) || (study?.outputs ?? []).some((o) => o.component_name === null);

  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content">Aller au contenu</a>
      <aside className="sidebar">
        <div className="brand"><Zap size={22} aria-hidden /> GUImodGMS</div>
        <nav aria-label="Navigation principale">
          <ul className="nav-list">
            <li><NavLink to="/" end className="nav-link"><LayoutDashboard size={18} aria-hidden /> Vue d'ensemble</NavLink></li>
            <li><NavLink to="/sets" className="nav-link"><Layers size={18} aria-hidden /> Ensembles</NavLink></li>
            <li><NavLink to="/runs" className="nav-link"><Play size={18} aria-hidden /> Calculs</NavLink></li>
          </ul>
        </nav>
        <nav aria-label="Composants">
          <div className="nav-section-title">Composants</div>
          <ul className="nav-list">
            {(study?.components ?? []).map((component) => (
              <li key={component.name}>
                <NavLink to={`/components/${component.name}`} className="nav-link">
                  <span className="color-dot" style={{ background: component.color }} aria-hidden /> {component.label}
                </NavLink>
              </li>
            ))}
            {hasUnassigned && (
              <li><NavLink to="/components/_unassigned" className="nav-link"><Boxes size={18} aria-hidden /> Non rattachés</NavLink></li>
            )}
          </ul>
        </nav>
        <div className="sidebar-footer">
          <button type="button" className="button" onClick={toggleTheme} aria-label={`Passer en thème ${theme === "dark" ? "clair" : "sombre"}`}>
            {theme === "dark" ? <Sun size={16} aria-hidden /> : <Moon size={16} aria-hidden />} Thème {theme === "dark" ? "clair" : "sombre"}
          </button>
        </div>
      </aside>
      <main id="main-content" className="main">
        <Outlet />
      </main>
    </div>
  );
}
