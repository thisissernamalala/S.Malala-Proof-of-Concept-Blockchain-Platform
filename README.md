# S.Malala-Proof-of-Concept-Blockchain-Platform
Proof of concept Blockchain simulation

# Peer-to-Peer Solar Energy Trading

This project is a **proof of concept** I designed and implemented to explore how **peer-to-peer (P2P) solar energy trading** could operate within a local community. The aim is to simulate the **market logic** and **transaction flow** that would exist if households could directly buy and sell excess solar energy to one another — *without needing a traditional central utility company to set prices.*

The work focuses on the **economic model**, **trading mechanism**, and **ledger-style transaction transparency**, rather than building a full blockchain network. The system imitates the *behavior* of decentralized trading in a simplified and understandable way.

---

## How It Works

Each household (or participant) is represented as an **agent** with:
- A current energy balance (surplus or deficit)
- A willingness to buy or sell at certain price ranges
- A behavior model that updates each round based on supply/demand

During each "trading hour":
1. **Sellers** submit offers of how much energy they’re willing to sell and at what minimum price.
2. **Buyers** submit bids of how much they want to buy and their maximum price.
3. The system runs a **double-auction matching loop** that pairs buyers and sellers fairly.
4. When a match happens:
   - Energy is transferred between participants.
   - A transaction is recorded on a **local ledger** (chain-like log).
   - Balances and savings are updated.

This gives a realistic view of:
- Pricing changes over time
- Market behavior under different conditions
- How households benefit financially

---

## Why This is a Proof of Concept

This system **is not running on a real blockchain**. Instead, it:
- Simulates the trading logic *as if* it were decentralized.
- Uses Python to store sequential transaction records similar to a blockchain ledger.
- Focuses on **market feasibility**, not node-to-node networking or consensus algorithms.

The goal is to **show the idea works conceptually** before implementing it on platforms like Hyperledger, Ethereum, or Corda.

