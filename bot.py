import discord
from discord.ext import commands
from discord import app_commands
import requests
from datetime import datetime, timedelta
import asyncio
import os

# ================= CONFIG =================
OMDB_API_KEY = "9bcb8722"    # <-- Replace with your OMDb key
GMT_OFFSET = 3                         # GMT+3 for your movie time
BOT_TOKEN = os.getenv("DISCORD_TOKEN")

# ================= INTENTS =================
intents = discord.Intents.default()
intents.message_content = True
intents.members = True
intents.reactions = True

bot = commands.Bot(command_prefix="!", intents=intents)

# ================= INVITES =================
# Stores message_id : (user_id, movie, time_str, channel_id)
invites = {}

# ================= OMDB FUNCTION =================
def get_movie_data(title):
    try:
        title_encoded = requests.utils.quote(title)  # safe for URLs
        url = f"http://www.omdbapi.com/?t={title_encoded}&apikey={OMDB_API_KEY}"
        response = requests.get(url)
        data = response.json()

        if data.get("Response") == "False":
            print(f"OMDb error: {data.get('Error')}")
            return None

        return {
            "title": data.get("Title"),
            "year": data.get("Year"),
            "rating": data.get("imdbRating"),
            "plot": data.get("Plot"),
            "poster": data.get("Poster")
        }
    except Exception as e:
        print(f"OMDb request failed: {e}")
        return None

# ================= ON READY =================
@bot.event
async def on_ready():
    await bot.tree.sync()
    print(f"Logged in as {bot.user}")

# ================= SLASH COMMAND /FILM =================
@bot.tree.command(name="film", description="Send a movie night invite to a role")
@app_commands.describe(
    movie="Name of the movie",
    time="Movie time in HH:MM (24-hour) GMT+3",
    role="Role to invite"
)
async def film(interaction: discord.Interaction, movie: str, time: str, role: discord.Role):

    members = [member for member in role.members if not member.bot]

    if not members:
        await interaction.response.send_message(
            f"❌ No members found in role '{role.name}'.",
            ephemeral=True
        )
        return

    await interaction.response.send_message("📩 Sending movie invites...")

    # Convert HH:MM to UTC datetime
    try:
        hours, minutes = map(int, time.split(":"))
    except ValueError:
        await interaction.channel.send("❌ Invalid time format! Use HH:MM (24-hour).")
        return

    now_utc = datetime.utcnow()
    movie_time_utc = datetime(
        year=now_utc.year,
        month=now_utc.month,
        day=now_utc.day,
        hour=hours - GMT_OFFSET,   # convert GMT+3 to UTC
        minute=minutes
    )
    # If movie time already passed today, schedule for tomorrow
    if movie_time_utc < now_utc:
        movie_time_utc += timedelta(days=1)

    # ================= SEND DMs =================
    for member in members:
        try:
            dm = await member.create_dm()

            # First, send friendly message
            intro_text = (
                f" Selametler {member.display_name}!\n"
                f":projector: **{movie}** sineması **{time}** saatinde teşrif edilecektir.\n \n"
                "Eğer dilerseniz, bizlerle beraber bu nezih ziyafetin tadına varmanızı canı gönülden arzu ederiz.\n"
                "**Bize** **katılma** **arzusunda** **olur** **musunuz?** :eyes: \n"
                "Aşağıda tepkilerinizi bildirmenizi istirham ederiz.\n\n"
                "(*Sizin* *kıymetli* *huzurunuzda* *bu* *hoş* *vakti* *geçirmek*, *gerçekten* *bir* *bahtiyarlık* *olacaktır*.)"
              
            )
            message = await dm.send(intro_text)

            # Add reactions to this message
            await message.add_reaction("✅")
            await message.add_reaction("❌")

            # Then attempt to send IMDb + Trailer embed
            try:
                movie_data = get_movie_data(movie)
                if movie_data:
                    trailer_url = f"https://www.youtube.com/results?search_query={movie.replace(' ', '+')}+trailer"
                    embed = discord.Embed(
                        title=f"{movie_data['title']} ({movie_data['year']})",
                        description=movie_data['plot'],
                        color=discord.Color.blue(),
                        url=trailer_url  # clickable title
                    )
                    embed.add_field(name="IMDb Puanı", value=movie_data['rating'], inline=True)
                    embed.add_field(name="Fragman", value=f"[Linke tıklayınız]({trailer_url})", inline=True)
                    if movie_data['poster'] and movie_data['poster'] != "N/A":
                        embed.set_thumbnail(url=movie_data['poster'])
                    embed.set_footer(text="IMDb puanı ve fragman linki paylaşılmıştır.Foxflix İyi Seyirler Diler...")
                    await dm.send(embed=embed)
                else:
                    await dm.send("⚠️ Imdb linkini beceremedim （◞‸◟'）")
            except Exception as e:
                print(f"Failed to send embed for {member.display_name}: {e}")
                await dm.send("⚠️ Something went wrong while fetching movie info.")

            # Track this invite for reaction responses
            invites[message.id] = (member.id, movie, time, interaction.channel.id)

        except discord.Forbidden:
            print(f"Cannot DM {member.display_name}")

    await interaction.channel.send(
        f"🎬 Invites sent to role **{role.name}** for **{movie}** at **{time} GMT+3**!"
    )

    # ================= SCHEDULE 1-HOUR REMINDERS =================
    reminder_time = movie_time_utc - timedelta(hours=1)
    delay = (reminder_time - now_utc).total_seconds()

    if delay > 0:
        async def send_reminder(member, movie, time_str):
            await asyncio.sleep(delay)
            try:
                dm = await member.create_dm()
                await dm.send(f"⏰ Hatırlatma! **{movie}** seyiri **{time_str}** vaktinde başlamaktadır!")
            except discord.Forbidden:
                print(f"Cannot send reminder to {member.display_name}")

        for member in members:
            bot.loop.create_task(send_reminder(member, movie, time))

# ================= REACTION HANDLER =================
@bot.event
async def on_reaction_add(reaction, user):
    if user.bot:
        return

    message = reaction.message

    if message.id not in invites:
        return

    user_id, movie, time_str, channel_id = invites[message.id]

    if user.id != user_id:
        return

    channel = bot.get_channel(channel_id)

    if str(reaction.emoji) == "✅":
        await channel.send(f"✅ **{user.display_name}**  buluşmamıza iştirak eylemekte ve bizleri onurlandırmaktadır !")
    elif str(reaction.emoji) == "❌":
        await channel.send(f"❌ **{user.display_name}** maalesef bu hoş buluşmamıza teşrif edememektedir.")

# ================= RUN BOT =================
bot.run(BOT_TOKEN)
