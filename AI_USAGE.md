# AI usage

I used ChatGPT to understand the task, and implement logic.

## Tools

ChatGPT

## What AI got wrong

ChatGPT first suggested sending ServerSentEvent objects directly through EventSourceResponse, but the public test failed because the objects could not be encoded. I fixed this by converting the event data to JSON and sending it in the correct SSE format.

## In my own words


1. Why is it safe to switch provider before the first token and not after?
before the first token the user hasn't received any answer yet so we can switch to another provider if the first one fails
after it switching could mix two different answers and make the response inconsistent

2. Which checks did you put before the stream starts, and why could they not be error events instead?
request body, the tenant ID and the language
because they need to return normal HTTP errors like 422 or 429 while after the stream starts the response status is already 200