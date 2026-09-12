import asyncio
import json
import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch
import discord
import config as c
from ticket_data import Store,CATEGORIES
from ticket_views import Panel,TicketView,RatingView,TicketForm,RatingForm,TranscriptButton
from tickets import Tickets
from transcripts import message_html,export_html


class StoreTests(unittest.TestCase):
    def test_limit_claim_rating_and_restart(self):
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp); s=Store(p)
            t=s.create(c.GUILD_ID,123,'Rafa','duvidas',['Ajuda'])
            with self.assertRaises(sqlite3.IntegrityError): s.create(c.GUILD_ID,123,'Rafa','bug',['erro'])
            s.update(t['id'],state='open',channel_id=100)
            self.assertTrue(s.claim(t['id'],234))
            self.assertFalse(s.claim(t['id'],345))
            s.update(t['id'],state='closed')
            self.assertFalse(s.rate(t['id'],999,5,'ótimo'))
            self.assertTrue(s.rate(t['id'],123,5,'ótimo'))
            self.assertFalse(s.rate(t['id'],123,1,'outra nota'))
            s.create(c.GUILD_ID,123,'Rafa','duvidas',['outra pergunta'])
            s.db.close(); s=Store(p)
            self.assertEqual(s.get(t['id'])['rating'],5)
            self.assertEqual(s.get(t['id'])['assignee_id'],234)
            s.db.close()


class TicketTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.guild=Mock(spec=discord.Guild,id=c.GUILD_ID,filesize_limit=10_000_000)
        self.role=Mock(spec=discord.Role,id=c.STAFF_ROLE_IDS[0]);self.role.is_default.return_value=False
        self.guild.get_role.return_value=self.role
        self.guild.default_role=Mock(spec=discord.Role,id=c.GUILD_ID)
        self.guild.me=Mock(spec=discord.Member,id=987)
        self.staff=Mock(spec=discord.Member,id=234,bot=False,roles=[self.role],guild=self.guild)
        self.owner=Mock(spec=discord.Member,id=123,bot=False,roles=[],guild=self.guild,display_name='Rafa',mention='<@123>')
        self.guild.get_member.return_value=self.owner
        self.bot=Mock(get_guild=Mock(return_value=self.guild),user=Mock(id=987),intents=Mock(message_content=True))
        self.s=Tickets(self.bot,Path(self.temp.name))

    async def asyncTearDown(self):
        await self.s.stop()
        self.temp.cleanup()

    def ticket(self):
        t=self.s.store.create(c.GUILD_ID,123,'Rafa','denuncia',['a']*5)
        self.s.store.update(t['id'],state='open',channel_id=100,message_id=200)
        return self.s.store.get(t['id'])

    async def test_views_and_forms_valid(self):
        for view in (Panel(self.s),TicketView(self.s),RatingView(self.s)):
            self.assertTrue(view.is_persistent())
            self.assertLessEqual(view.total_children_count,40)
            view.to_components()
        for key, (_,_,_,qs) in CATEGORIES.items():
            form=TicketForm(self.s,key)
            self.assertEqual(len(form.children),len(qs))
            data=form.to_dict()
            self.assertLessEqual(len(data['components']),5)
            self.assertEqual([x['label'] for x in data['components']],qs)
            t=self.s.store.create(c.GUILD_ID,1000+list(CATEGORIES).index(key),'Rafa',key,['@everyone *<script>*'*35]*len(qs))
            t.update(state='open',channel_id=100)
            v=TicketView(self.s,t)
            def text_size(items):
                return sum(len(x.get('content',''))+text_size(x.get('components',[])) for x in items)
            self.assertLess(text_size(v.to_components()),4000)
        self.assertTrue(RatingForm(self.s,1,5).comment.required)

    async def test_archived_permission_isolation(self):
        permissions=self.s.overwrites(self.guild,self.owner,archived=True)
        self.assertFalse(permissions[self.owner].view_channel)
        self.assertFalse(permissions[self.owner].send_messages)
        self.assertFalse(permissions[self.guild.default_role].view_channel)
        self.assertTrue(permissions[self.role].view_channel)
        self.assertFalse(permissions[self.role].send_messages)
        self.assertTrue(permissions[self.guild.me].send_messages)

    async def test_claim_race_and_author_cannot_claim(self):
        t=self.ticket(); self.s.refresh=AsyncMock()
        other=Mock(spec=discord.Member,id=345,bot=False,roles=[self.role],guild=self.guild)
        result=await asyncio.gather(self.s.claim(t['id'],self.staff),self.s.claim(t['id'],other))
        self.assertEqual(sum(result),1)
        self.s.store.update(t['id'],state='open',assignee_id=None)
        self.owner.roles=[self.role]
        self.assertFalse(await self.s.claim(t['id'],self.owner))

    async def test_auto_claim_only_staff_messages(self):
        t=self.ticket();self.s.claim=AsyncMock()
        for author in [self.owner,Mock(spec=discord.Member,id=456,bot=True,guild=self.guild,roles=[self.role])]:
            await self.s.on_message(Mock(author=author,guild=self.guild,channel=Mock(id=100)))
        self.s.claim.assert_not_awaited()
        await self.s.on_message(Mock(author=self.staff,guild=self.guild,channel=Mock(id=100)))
        self.s.claim.assert_awaited_once_with(t['id'],self.staff)

    async def test_two_forms_create_one_ticket(self):
        i=Mock(user=self.owner,guild=self.guild,guild_id=c.GUILD_ID)
        i.response.is_done.return_value=True;i.followup.send=AsyncMock()
        self.s.preflight=AsyncMock()
        async def finish(t,guild,owner):
            await asyncio.sleep(0)
            self.s.store.update(t['id'],state='open',channel_id=100)
        self.s.finish_create=AsyncMock(side_effect=finish)
        await asyncio.gather(self.s.create(i,'duvidas',['ajuda']),self.s.create(i,'duvidas',['ajuda']))
        self.assertEqual(self.s.finish_create.await_count,1)

    async def test_close_exports_before_archiving_and_resumes(self):
        t=self.ticket()
        channel=Mock(id=100,category_id=c.TICKET_OPEN_CATEGORY_ID,mention='<#100>',edit=AsyncMock())
        archive=Mock(spec=discord.CategoryChannel,id=c.TICKET_ARCHIVE_CATEGORY_ID,channels=[])
        logs=Mock(send=AsyncMock(return_value=Mock(id=999)))
        logs.permissions_for.return_value.view_channel=False
        self.s.channel=AsyncMock(side_effect=lambda guild,id: {100:channel,c.TICKET_ARCHIVE_CATEGORY_ID:archive,c.TICKET_LOG_ID:logs}[id])
        self.s.refresh=AsyncMock();self.s.deliver_dm=AsyncMock()
        with patch('tickets.export_html',new=AsyncMock(side_effect=OSError('disk failure'))):
            with self.assertRaises(OSError): await self.s.close_ticket(t['id'],self.staff,'Resolvido')
        self.assertEqual(self.s.store.get(t['id'])['state'],'closing')
        self.assertFalse(any('category' in call.kwargs for call in channel.edit.call_args_list))
        logs.send.assert_not_awaited();self.s.deliver_dm.assert_not_awaited()
        async def export(ch,t,path): path.write_text('html',encoding='utf-8')
        with patch('tickets.export_html',new=AsyncMock(side_effect=export)):
            await self.s.close_ticket(t['id'],self.staff,'Novo motivo')
        final=self.s.store.get(t['id'])
        self.assertEqual(final['state'],'closed')
        self.assertEqual(final['reason'],'Resolvido')
        perms=channel.edit.call_args.kwargs['overwrites']
        self.assertFalse(perms[self.owner].view_channel)
        logs.send.assert_awaited_once();self.s.deliver_dm.assert_awaited_once()

    async def test_nonstaff_cannot_close(self):
        t=self.ticket()
        with self.assertRaises(ValueError): await self.s.close_ticket(t['id'],self.owner,'teste')
        self.assertEqual(self.s.store.get(t['id'])['state'],'open')

    async def test_recovery_refreshes_claim_and_releases_deleted_channel(self):
        t=self.ticket()
        error=discord.NotFound(Mock(status=404,reason='Not Found'), 'gone')
        self.s.channel=AsyncMock(side_effect=error)
        self.guild.fetch_channel=AsyncMock(side_effect=error)
        await self.s.recover()
        self.assertIsNone(self.s.store.active(c.GUILD_ID,123))
        self.s.store.update(t['id'],state='claimed',assignee_id=234)
        self.s.channel=AsyncMock(return_value=Mock())
        self.s.pending_refresh.add(t['id'])
        self.s.refresh=AsyncMock();self.s.schedule_name=Mock()
        await self.s.recover()
        self.s.refresh.assert_awaited_once()

    async def test_blocked_dm_is_recorded_without_reopening_ticket(self):
        t=self.ticket();self.s.store.update(t['id'],state='closed')
        user=Mock(create_dm=AsyncMock(side_effect=discord.Forbidden(Mock(status=403,reason='Forbidden'),'closed')))
        self.bot.get_user.return_value=user
        logs=Mock(send=AsyncMock());self.s.channel=AsyncMock(return_value=logs)
        await self.s.deliver_dm(self.s.store.get(t['id']))
        closed=self.s.store.get(t['id'])
        self.assertEqual(closed['state'],'closed')
        self.assertEqual(closed['dm_failed'],1)
        logs.send.assert_awaited_once()

    async def test_rating_and_transcript_owner_check(self):
        t=self.ticket();self.s.store.update(t['id'],state='closed',dm_message_id=300)
        view=RatingView(self.s)
        i=Mock(message=Mock(id=300),user=Mock(id=666),guild_id=None)
        i.response.is_done.return_value=False;i.response.send_message=AsyncMock();i.response.send_modal=AsyncMock()
        for button in view.children[0].children[0].children:
            await button.callback(i)
        await TranscriptButton(self.s).callback(i)
        self.assertEqual(i.response.send_message.await_count,6)
        i.response.send_modal.assert_not_awaited()
        i.user.id=123
        await view.children[0].children[0].children[4].callback(i)
        i.response.send_modal.assert_awaited_once()


class HtmlTests(unittest.IsolatedAsyncioTestCase):
    async def test_html_escapes_and_reads_all_messages(self):
        m=Mock(content='<script>alert(1)</script>',components=[],embeds=[],edited_at=None,
               created_at=datetime.now(timezone.utc),author=Mock(display_name='<img onerror=x>',id=123))
        m.attachments=[Mock(url='javascript:alert(1)',filename='bad'),Mock(url='https://example.com/file.png',filename='<proof>')]
        rendered=message_html(m)
        self.assertNotIn('<script>',rendered);self.assertNotIn('javascript:',rendered)
        self.assertIn('&lt;script&gt;',rendered);self.assertIn('&lt;proof&gt;',rendered)
        async def history(**kwargs):
            self.assertIsNone(kwargs['limit']);self.assertTrue(kwargs['oldest_first'])
            for _ in range(3): yield m
        channel=Mock(history=history)
        ticket=dict(id=1,category='duvidas',answers=json.dumps(['hello']),owner_id=123,owner_name='Rafa',assignee_id=234,closed_by=234,closed_at='now',reason='done')
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'test.html';await export_html(channel,ticket,path)
            self.assertEqual(path.read_text(encoding='utf-8').count('<article>'),3)
            self.assertFalse(path.with_suffix('.tmp').exists())


if __name__=='__main__': unittest.main()
