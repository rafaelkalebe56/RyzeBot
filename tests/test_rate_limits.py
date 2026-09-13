import asyncio
import unittest
import discord
from discord.http import Ratelimit
from discord_rate_limits import install


class RateLimitTests(unittest.IsolatedAsyncioTestCase):
    async def test_long_window_with_available_tokens_does_not_block(self):
        install()
        bucket=Ratelimit(30)
        bucket.limit=50
        bucket.remaining=45
        bucket.reset_after=30333.06
        bucket.expires=asyncio.get_running_loop().time()+30333.06
        await bucket.acquire()
        self.assertEqual(bucket.remaining,44)
        self.assertEqual(bucket.outgoing,1)
        await bucket.__aexit__(None,None,None)
        self.assertEqual(bucket.outgoing,0)

    async def test_exhausted_long_window_still_raises(self):
        install()
        bucket=Ratelimit(30)
        bucket.remaining=0
        bucket.reset_after=30333.06
        bucket.expires=asyncio.get_running_loop().time()+30333.06
        with self.assertRaises(discord.RateLimited):
            await bucket.acquire()

    async def test_concurrent_acquire_cannot_spend_same_token_twice(self):
        install()
        bucket=Ratelimit(30)
        bucket.remaining=1
        bucket.reset_after=30333.06
        bucket.expires=asyncio.get_running_loop().time()+30333.06
        results=await asyncio.gather(bucket.acquire(),bucket.acquire(),return_exceptions=True)
        self.assertEqual(sum(isinstance(x,discord.RateLimited) for x in results),1)
        self.assertEqual(bucket.remaining,0)
        self.assertEqual(bucket.outgoing,1)
