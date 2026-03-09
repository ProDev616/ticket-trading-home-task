Approach

My goal was to build a simple but practical bidding engine that identifies sections where the expected resale value exceeds the acquisition cost while controlling downside risk.

For each event and section, I estimated an expected resale value using the Average Transaction Price (ATP). Since the prompt states that resale carries a 10% all-in cost, I discounted ATP by 10% to approximate the net revenue we would receive after selling the ticket.

expected_resale_value = ATP × 0.90

A section becomes a potential bid candidate if:

The event has strong liquidity (daily sales volume)

Primary inventory is sold out or limited, indicating demand pressure

The expected resale value exceeds the current market bid

The spread is large enough to justify risk

I then placed bids below the net resale estimate to preserve margin.

Capital allocation was determined by combining:

Event liquidity

Section-level inventory

Spread between expected resale and current bid

Higher liquidity sections received more capital because they provide a faster exit and lower holding risk.

The total capital deployed across all bids was capped at the $50,000 budget.

Section Normalization

Section names varied across listings (for example: "SEC 101", "Section 101", "101", etc.).
I normalized section names by:

Converting to uppercase

Removing punctuation

Standardizing common prefixes such as SEC, SECTION, ORCH, etc.

This allowed the engine to aggregate data from multiple sources for the same section.

Trade-offs

This model intentionally favors simplicity and interpretability.

Some key trade-offs:

ATP vs listing prices

Listing prices represent seller expectations

ATP reflects actual completed transactions

I relied primarily on ATP because it better represents true market clearing prices.

Liquidity filtering

Sections with low daily volume were avoided even if spreads looked attractive, because the risk of holding inventory increases when exit liquidity is low.

Primary inventory impact

Events with substantial unsold primary inventory were deprioritized because they cap resale upside.

Where AI Helped

AI helped with:

Structuring the bidding logic

Designing the normalization approach for section names

Drafting the script architecture

Quickly prototyping calculations for expected value and risk filters

It also helped generate initial heuristics for capital allocation.

Where I Corrected AI

Some suggestions from AI required adjustment:

Over-reliance on listing prices

Initial suggestions used lowest ask prices heavily.
However, ask prices often overstate the real market value. I corrected this by emphasizing ATP and actual sales velocity.

Ignoring primary inventory

AI initially treated all events similarly. I adjusted the logic to reduce bids when primary inventory remained available, since that creates downward pressure on resale prices.

Capital allocation

The initial AI suggestion spread capital evenly.
I instead concentrated capital in high-liquidity sections, where inventory turnover is faster.

Data I Would Want for a Production System

To make this system production-ready, I would want additional data:

Historical price curves

Price evolution as the event approaches

Volatility of ticket prices

Seat-level attributes

Row number

View obstructions

Seat desirability scoring

Market depth

Full bid/ask ladder

Liquidity at each price level

Real-time demand signals

Page views

Search frequency

Cart activity

Inventory changes

Rate at which primary inventory sells out

New ticket releases

Competitive activity

How often competing bids are filled

Bid success rate by section

Time-to-event effects

Price elasticity depending on how close the event date is

These features would enable more advanced models such as:

price forecasting

inventory risk models

dynamic bidding strategies

Summary

The engine focuses on identifying sections where real transaction prices (ATP) imply profitable resale opportunities, while prioritizing liquidity and limiting capital exposure.

The strategy emphasizes:

real sales data over listing prices

liquidity over theoretical margin

selective bidding rather than covering every section

This approach produces a simple but robust baseline that could be expanded with richer market data and predictive modeling.