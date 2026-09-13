import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, AsyncMock, patch
import discord
import config as c
from presence import Presence, PresencePanel, authorized
from tickets import Tickets, CreationDelayed


class PresenceTests(unittest.IsolatedAsyncioTestCase):
    async def test_custom_status_saved_restored_and_cleared(self):
        with tempfile.TemporaryDirectory() as temp:
            bot=Mock(change_presence=AsyncMock())
            service=Presence(bot,Path(temp))
            await service.update('💭 Novidades do RyzeMC')
            payload=bot.change_presence.call_args.kwargs['activity'].to_dict()
            self.assertEqual(payload['type'],4)
            self.assertEqual(payload['state'],'💭 Novidades do RyzeMC')
            self.assertNotIn('emoji',payload)
            with self.assertRaises(ValueError): await service.update('rápido demais')
            restored=Presence(bot,Path(temp))
            await restored.restore()
            self.assertEqual(restored.text,'💭 Novidades do RyzeMC')
            await restored.update('')
            self.assertIsNone(bot.change_presence.call_args.kwargs['activity'])
            self.assertEqual(Presence(bot,Path(temp)).text,'')

    async def test_admin_only_components(self):
        member=Mock(spec=discord.Member)
        member.guild_permissions.administrator=False
        i=Mock(guild_id=c.GUILD_ID,user=member)
        self.assertFalse(authorized(i))
        member.guild_permissions.administrator=True
        self.assertTrue(authorized(i))
        i.guild_id=None
        self.assertFalse(authorized(i))
        with tempfile.TemporaryDirectory() as temp:
            view=PresencePanel(Presence(Mock(),Path(temp)))
            self.assertEqual(view.to_components()[0]['type'],17)


class QueueTests(unittest.IsolatedAsyncioTestCase):
    async def test_long_rate_limit_survives_restart_and_resumes(self):
        with tempfile.TemporaryDirectory() as temp:
            bot=Mock(get_guild=Mock(return_value=Mock()))
            s=Tickets(bot,Path(temp))
            t=s.store.create(c.GUILD_ID,123,'Rafa','duvidas',['ajuda'])
            s._finish_create=AsyncMock(side_effect=discord.RateLimited(30333.06))
            with patch('tickets.time.time',return_value=1000):
                with self.assertRaises(CreationDelayed): await s.finish_create(t,Mock())
                self.assertEqual(float(s.store.setting('creation_retry_at')),31335)
                await s.recover()
                self.assertEqual(s._finish_create.await_count,1)
                self.assertIn('<t:31335:R>',s.creation_wait_message())
            await s.stop()
            s=Tickets(bot,Path(temp));s._finish_create=AsyncMock()
            with patch('tickets.time.time',return_value=2000):
                await s.recover()
                s._finish_create.assert_not_awaited()
                with self.assertRaises(CreationDelayed): await s.finish_create(t,Mock())
            with patch('tickets.time.time',return_value=31336):
                await s.recover()
                s._finish_create.assert_awaited_once()
            await s.stop()

    async def test_simultaneous_requests_share_cooldown(self):
        with tempfile.TemporaryDirectory() as temp:
            s=Tickets(Mock(),Path(temp))
            t=s.store.create(c.GUILD_ID,123,'Rafa','duvidas',['ajuda'])
            u=s.store.create(c.GUILD_ID,124,'Outro','duvidas',['ajuda'])
            s._finish_create=AsyncMock(side_effect=discord.RateLimited(100))
            with patch('tickets.time.time',return_value=1000):
                results=await asyncio.gather(s.finish_create(t,Mock()),s.finish_create(u,Mock()),return_exceptions=True)
                self.assertTrue(all(isinstance(r,CreationDelayed) for r in results))
                self.assertEqual(s._finish_create.await_count,1)
            await s.stop()
