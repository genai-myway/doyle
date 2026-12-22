# Food Bills

For food bills, search each requested sender separately:
Zomato noreply@zomato.com and Swiggy noreply@swiggy.in. Use search_gmail with
sender and the requested date range. For relative dates call current_datetime.
Continue using next_page_token with identical filters until exhausted or the
requested count is reached. Verify sender_email matches the exact address.
Shortlist order confirmations and receipts, excluding promotions and offers.
Read shortlisted messages with read_gmail. Extract the service, order date,
restaurant, order ID, final paid/payable amount, currency and status only when
stated. Group by service and order ID to avoid counting updates twice. Flag
possible duplicates without IDs. Separate refunds and discounts from final
amounts. Report incomplete coverage and missing amounts.
