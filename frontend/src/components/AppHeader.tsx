import { ReactNode } from "react";
import BudgetStatus from "./BudgetStatus";

type Props = {
  mock?: boolean;
  paperTitle?: string;
  sessionId?: string | null;
  onHome: () => void;
  children?: ReactNode;
};

export default function AppHeader({ mock, paperTitle, sessionId, onHome, children }: Props) {
  return (
    <>
      <header className="app-header">
        <button className="brand" onClick={onHome}>
          Paper2Learn
        </button>
        {paperTitle && <p className="header-title">{paperTitle}</p>}
        <div className="header-actions">
          <BudgetStatus mock={mock} sessionId={sessionId} />{children}
        </div>
      </header>

      {mock && (
        <p className="mock-banner" role="status">
          Mock mode: this content is fake and no model read the paper.
        </p>
      )}
    </>
  );
}
