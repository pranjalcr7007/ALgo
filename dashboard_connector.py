import json
from pathlib import Path

class DashboardRiskConnector:
    """
    A lightweight connector for trading algorithms to ingest the live
    holistic market risk state calculated by the Sentiment Dashboard.
    """
    def __init__(self, state_file="market_risk_state.json"):
        self.state_path = Path(__file__).parent / state_file

    def get_latest_state(self) -> dict:
        """Reads the latest serialized JSON state dumped by the dashboard."""
        if not self.state_path.exists():
            return {}
        try:
            return json.loads(self.state_path.read_text())
        except Exception:
            return {}

    def get_recommended_exposure(self) -> float:
        """
        Returns a suggested multiplier for position sizing (0.0 to 1.0)
        based on the dashboard's macro score and panic flags.
        """
        state = self.get_latest_state()
        if not state:
            return 0.5  # Safe default if dashboard offline

        # 1. Hard check for panic modes
        panic = state.get("panic", {})
        if panic.get("triggered"):
            # If the market is actively panicking (e.g. VIX spike + institutional selling)
            return 0.0  # Suggest total square-off / hedging

        # 2. Check the composite score (1 to 5 scale)
        comp = state.get("composite")
        if comp is None:
            return 0.5

        if comp >= 4.0:
            return 1.0   # Strong bullish macro - full deployment
        elif comp >= 3.0:
            return 0.8   # Mildly bullish
        elif comp >= 2.0:
            return 0.5   # Weak / Choppy - half positions
        else:
            return 0.25  # Bearish - light deployment only for quick scalps

    def get_risk_factors(self) -> list:
        """Returns any active warning signals for logging or alert logic."""
        state = self.get_latest_state()
        return state.get("panic", {}).get("reasons", [])

    def print_status(self):
        state = self.get_latest_state()
        print(f"=== MARKET DASHBOARD CONNECTOR ===")
        print(f"Composite Score:  {state.get('composite')}/5.0")
        print(f"Target Exposure:  {self.get_recommended_exposure() * 100}%")
        print(f"Panic Triggered:  {state.get('panic', {}).get('triggered')}")
        for r in self.get_risk_factors():
            print(f" ⚠️ {r}")

if __name__ == "__main__":
    # Test the connector
    connector = DashboardRiskConnector()
    connector.print_status()
