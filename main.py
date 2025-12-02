

import discord
from discord.ext import commands
import logging
from dotenv import load_dotenv
import os
import json
from datetime import datetime
import threading
from flask import Flask, jsonify

# --- Basic Setup ---
load_dotenv()
token = os.getenv('DISCORD_TOKEN')  # For production, load from .env

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s:%(levelname)s:%(name)s: %(message)s',
    handlers=[
        logging.FileHandler(filename='discord.log', encoding='utf-8', mode='a'),  # Changed to 'a' for append
        logging.StreamHandler()  # Also output to console
    ]
)
logger = logging.getLogger('discord')  # Get the discord logger

intents = discord.Intents.default()
intents.members = True
intents.message_content = True
bot = commands.Bot(command_prefix='.', intents=intents)

# --- Data Storage and Constants ---
INSIGNIAS_FILE = 'insignias.json'
USER_INSIGNIAS_FILE = 'user_insignias.json'

# Rarity system with colors
RARITIES = {
    'Mundane': {'color': 0x1AFF00, 'emoji': '🟩', 'order': 1},
    'Standard': {'color': 0xFF0000, 'emoji': '♦️', 'order': 2},
    'Superior': {'color': 0x8800FF, 'emoji': '🟣', 'order': 3},
    'Masterful': {'color': 0xFFC300, 'emoji': '⭐', 'order': 4},
    'Exotic': {'color': 0x00FFBE, 'emoji': '🩵', 'order': 5}
}


# --- JSON Helper Functions ---
def load_json_file(filename):
    """Load data from JSON file, create empty dict if file doesn't exist"""
    try:
        with open(filename, 'r', encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        return {}
    except json.JSONDecodeError:
        logger.error(f"Error decoding JSON from {filename}. File might be corrupted. Returning empty dictionary.")
        return {}


def save_json_file(filename, data):
    """Save data to JSON file"""
    with open(filename, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=4)


def load_insignias():
    return load_json_file(INSIGNIAS_FILE)


def save_insignias(insignias):
    save_json_file(INSIGNIAS_FILE, insignias)


def load_user_insignias():
    """Load user insignias. Migrates old format if found."""
    data = load_json_file(USER_INSIGNIAS_FILE)
    migrated = False
    for user_id, user_data in list(data.items()):  # Iterate over a copy to allow modification
        # Check if user_data is a list (old format) or a dict without 'insignias' key (malformed)
        if isinstance(user_data, list) and all(isinstance(item, dict) for item in user_data):
            data[user_id] = {'insignias': user_data}
            logger.info(f"Migrated old user insignia data for {user_id}")
            migrated = True
        elif isinstance(user_data, dict) and 'insignias' not in user_data:
            # Handle cases where user_data might be an empty dict or other malformed data
            data[user_id] = {'insignias': []}
            logger.warning(f"Initialized empty 'insignias' list for user {user_id} due to malformed data.")
            migrated = True
    if migrated:
        save_json_file(USER_INSIGNIAS_FILE, data)
    return data


def save_user_insignias(user_insignias):
    save_json_file(USER_INSIGNIAS_FILE, user_insignias)


# --- New Helper: Find Insignia by ID or Name ---
def find_insignia(insignias_data, identifier):
    """
    Finds an insignia by its ID (3-digit string) or its exact name (case-insensitive).
    Returns (insignia_id, insignia_data) or (None, None).
    """
    # Try to find by ID first (assuming IDs are 3-digit strings)
    for insignia_id, insignia_data in insignias_data.items():
        if insignia_id == identifier:  # ID should be an exact 3-digit string
            return insignia_id, insignia_data

    # If not found by ID, try to find by name (case-insensitive)
    for insignia_id, insignia_data in insignias_data.items():
        if insignia_data['name'].lower() == identifier.lower():
            return insignia_id, insignia_data
    return None, None


# --- New Helper: Generate 3-digit ID ---
def generate_3_digit_id(insignias_data):
    """Generates a unique 3-digit string ID (e.g., '001', '042')"""
    for i in range(1, 1000):  # Max 999 insignias
        new_id = f"{i:03d}"  # Format as 001, 002, ..., 999
        if new_id not in insignias_data:
            return new_id
    return None  # No available IDs


# --- Flask Web Server Setup ---
app = Flask(__name__)


@app.route('/')
def home():
    return jsonify({"status": "Discord bot is running!"}), 200


def run_flask():
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port)
    logger.info(f"Flask server running on port {port}")


# --- Bot Events ---
@bot.event
async def on_ready():
    logger.info(f"Show Time, {bot.user.name}! | Currently connected to {len(bot.guilds)} server(s).")
    await bot.change_presence(activity=discord.Game(name=".help | Cogito, ergo sum"))  # Set bot status


# ### IMPROVEMENT 1: Global Error Handler ###
@bot.event
async def on_command_error(ctx, error):
    if isinstance(error, commands.CommandNotFound):
        return  # Ignore commands that don't exist
    elif isinstance(error, commands.MissingPermissions):
        await ctx.send("❌ You need administrator permissions to use this command!")
    elif isinstance(error, commands.MissingRequiredArgument):
        param_name = error.param.name if error.param else 'argument'
        await ctx.send(f"❌ Missing required argument: `{param_name}`. Please check the help command for correct usage.")
    elif isinstance(error, commands.MemberNotFound):
        await ctx.send(
            f"❌ Could not find the user '{error.argument}'. Please mention the user or provide their exact ID.")
    elif isinstance(error, commands.BadArgument):
        await ctx.send(f"❌ Bad argument provided: {error}. Please check your input.")
    elif isinstance(error, commands.CommandOnCooldown):
        await ctx.send(f"⏳ This command is on cooldown. Try again in {error.retry_after:.2f}s.")
    elif isinstance(error, commands.CommandInvokeError):
        # This catches errors within the command's logic
        original = error.original
        logger.exception(f"Error in command '{ctx.command}':", exc_info=original)  # Log the full traceback
        await ctx.send(
            f"❌ An unexpected error occurred while running the command. Please contact an admin. Error: `{original}`")
    else:
        logger.exception(f"Unhandled error in command '{ctx.command}':", exc_info=error)
        await ctx.send(f"❌ An unhandled error occurred: `{error}`")


# --- Admin Commands ---
@bot.command(name='c')
@commands.has_permissions(administrator=True)
async def create_insignia(ctx, name: str, rarity: str, *, description: str):
    """
    Create a new insignia (Admin only).
    Usage: .c "Insignia Name" Rarity_Type This is a description.
    If the name contains spaces, it MUST be wrapped in quotes.
    """
    rarity_title = rarity.title()
    if rarity_title not in RARITIES:
        valid_rarities = ', '.join(RARITIES.keys())
        await ctx.send(f"❌ Invalid rarity! Valid rarities are: {valid_rarities}")
        return

    insignias = load_insignias()

    # Check for name collision
    for existing_id, existing_insignia in insignias.items():
        if existing_insignia['name'].lower() == name.lower():
            await ctx.send(f"❌ An insignia with the name '{name}' already exists! Its ID is `{existing_id}`.")
            return

    # Generate a 3-digit ID
    insignia_id = generate_3_digit_id(insignias)
    if insignia_id is None:
        await ctx.send("❌ Cannot create insignia: Maximum number of 999 insignias reached!")
        return

    insignias[insignia_id] = {
        'id': insignia_id,  # Store the 3-digit ID
        'name': name,
        'rarity': rarity_title,
        'description': description,
        'created_by': str(ctx.author.id),
        'created_at': datetime.now().isoformat()
    }
    save_insignias(insignias)
    rarity_info = RARITIES[rarity_title]

    embed = discord.Embed(
        title="✅ Insignia Created!",
        description=f"**{name}** has been created successfully.",
        color=rarity_info['color']
    )
    embed.add_field(name="ID", value=f"`{insignia_id}`", inline=False)
    embed.add_field(name="Rarity", value=f"{rarity_info['emoji']} {rarity_title}", inline=True)
    embed.add_field(name="Description", value=description, inline=False)
    embed.set_footer(text=f"Created by {ctx.author.display_name}")
    await ctx.send(embed=embed)
    logger.info(f"Admin {ctx.author.name} created insignia: {name} (ID: {insignia_id}, {rarity_title})")


@bot.command(name='e')
@commands.has_permissions(administrator=True)
async def edit_insignia(ctx, insignia_identifier: str, new_name: str = None, new_rarity: str = None, *,
                        new_description: str = None):
    """
    Edit an existing insignia's name, rarity, or description (Admin only).
    Usage: .e <insignia_id_or_name> [new_name] [new_rarity] [new_description]
    Example: .e "001" "new name" Superior "updated description"
    """
    insignias = load_insignias()

    found_insignia_id, insignia = find_insignia(insignias, insignia_identifier)

    if found_insignia_id is None:
        await ctx.send(f"❌ Insignia '{insignia_identifier}' does not exist. Please provide its ID or exact name.")
        return

    changes = []

    if new_name and new_name.lower() != insignia['name'].lower():
        # Check if new name already exists for another insignia (excluding the current one)
        for existing_id, existing_insignia in insignias.items():
            if existing_id != found_insignia_id and existing_insignia['name'].lower() == new_name.lower():
                await ctx.send(f"❌ An insignia with the new name '{new_name}' already exists (ID: `{existing_id}`).")
                return

        changes.append(f"Name from '{insignia['name']}' to '{new_name}'")
        insignia['name'] = new_name

    if new_rarity:
        new_rarity_title = new_rarity.title()
        if new_rarity_title not in RARITIES:
            valid_rarities = ', '.join(RARITIES.keys())
            await ctx.send(f"❌ Invalid rarity! Valid rarities are: {valid_rarities}")
            return
        if insignia['rarity'] != new_rarity_title:
            changes.append(f"Rarity from '{insignia['rarity']}' to '{new_rarity_title}'")
            insignia['rarity'] = new_rarity_title

    if new_description:
        if insignia['description'] != new_description:
            changes.append(f"Description from '{insignia['description']}' to '{new_description}'")
            insignia['description'] = new_description

    if not changes:
        await ctx.send(
            f"ℹ️ No changes were specified or made for insignia '{insignia['name']}' (ID: `{found_insignia_id}`).")
        return

    insignias[found_insignia_id] = insignia  # Update the dictionary entry
    save_insignias(insignias)
    rarity_info = RARITIES[insignia['rarity']]

    embed = discord.Embed(
        title="📝 Insignia Updated!",
        description=f"**{insignia['name']}** (ID: `{found_insignia_id}`) has been updated successfully.",
        color=rarity_info['color']
    )
    embed.add_field(name="Rarity", value=f"{rarity_info['emoji']} {insignia['rarity']}", inline=True)
    embed.add_field(name="Description", value=insignia['description'], inline=False)
    embed.set_footer(text=f"Updated by {ctx.author.display_name}")
    await ctx.send(embed=embed)
    logger.info(
        f"Admin {ctx.author.name} edited insignia: {insignia_identifier} (ID: {found_insignia_id}). Changes: {', '.join(changes)}")


@bot.command(name='g')
@commands.has_permissions(administrator=True)
async def grant_insignia(ctx, user: discord.Member, *, insignia_identifier: str):
    """
    Grant an insignia to a user (Admin only) using its ID or exact name.
    Usage: .g @user <insignia_id_or_name>
    """
    insignias = load_insignias()
    user_insignias_data = load_user_insignias()

    found_insignia_id, insignia = find_insignia(insignias, insignia_identifier)

    if found_insignia_id is None:
        await ctx.send(f"❌ Insignia '{insignia_identifier}' doesn't exist! Please use its ID or exact name.")
        return

    user_id = str(user.id)

    # Initialize user's insignia data if they don't have any
    if user_id not in user_insignias_data:
        user_insignias_data[user_id] = {'insignias': []}

    # Check if user already has this insignia by its ID
    if any(ui['achievement'] == found_insignia_id for ui in user_insignias_data[user_id].get('insignias', [])):
        await ctx.send(
            f"❌ {user.display_name} already has the '{insignia['name']}' insignia (ID: `{found_insignia_id}`)!")
        return

    user_insignias_data[user_id].setdefault('insignias', []).append({
        'achievement': found_insignia_id,  # Store the ID here
        'granted_by': str(ctx.author.id),
        'granted_at': datetime.now().isoformat()
    })
    save_user_insignias(user_insignias_data)
    rarity_info = RARITIES[insignia['rarity']]

    embed = discord.Embed(
        title="✨ Insignia Unlocked!",
        description=f"**{user.mention}** has been granted an insignia!",
        color=rarity_info['color']
    )
    embed.add_field(name="Insignia", value=f"{insignia['name']} (`{found_insignia_id}`)", inline=True)
    embed.add_field(name="Rarity", value=f"{rarity_info['emoji']} {insignia['rarity']}", inline=True)
    embed.add_field(name="Description", value=insignia['description'], inline=False)
    embed.set_footer(text=f"Granted by {ctx.author.display_name}")
    await ctx.send(embed=embed)

    # Delete the command message
    try:
        await ctx.message.delete()
    except discord.Forbidden:
        logger.warning(f"Missing permissions to delete message in channel {ctx.channel.id}")
    except discord.HTTPException as e:
        logger.error(f"Failed to delete command message: {e}")

    logger.info(
        f"Admin {ctx.author.name} granted insignia '{insignia['name']}' (ID: {found_insignia_id}) to {user.name}")


@bot.command(name='r')
@commands.has_permissions(administrator=True)
async def revoke_insignia(ctx, user: discord.Member, *, insignia_identifier: str):
    """
    Revoke an insignia from a user (Admin only) using its ID or exact name.
    Usage: .r @user <insignia_id_or_name>
    """
    insignias = load_insignias()
    user_insignias_data = load_user_insignias()

    found_insignia_id, insignia = find_insignia(insignias, insignia_identifier)

    if found_insignia_id is None:
        await ctx.send(f"❌ Insignia '{insignia_identifier}' doesn't exist in the system.")
        return

    user_id = str(user.id)
    if user_id not in user_insignias_data or not user_insignias_data[user_id].get('insignias'):
        await ctx.send(f"❌ {user.display_name} has no insignias to revoke.")
        return

    original_insignia_count = len(user_insignias_data[user_id]['insignias'])
    # Filter out the insignia by its ID
    user_insignias_data[user_id]['insignias'] = [
        ui for ui in user_insignias_data[user_id]['insignias'] if ui['achievement'] != found_insignia_id
    ]

    if len(user_insignias_data[user_id]['insignias']) == original_insignia_count:
        await ctx.send(
            f"❌ {user.display_name} does not have the '{insignia['name']}' insignia (ID: `{found_insignia_id}`).")
        return

    save_user_insignias(user_insignias_data)

    embed = discord.Embed(
        title="⛔ Insignia Revoked!",
        description=f"The insignia **'{insignia['name']}'** (ID: `{found_insignia_id}`) has been revoked from {user.mention}.",
        color=discord.Color.red()
    )
    embed.set_footer(text=f"Revoked by {ctx.author.display_name}")
    await ctx.send(embed=embed)
    logger.info(
        f"Admin {ctx.author.name} revoked insignia '{insignia['name']}' (ID: {found_insignia_id}) from {user.name}")


@bot.command(name='d')
@commands.has_permissions(administrator=True)
async def delete_insignia(ctx, *, insignia_identifier: str):
    """
    Delete an insignia from the system and all users (Admin only) using its ID or exact name.
    Usage: .d <insignia_id_or_name>
    """
    insignias = load_insignias()

    found_insignia_id, insignia_to_delete = find_insignia(insignias, insignia_identifier)

    if found_insignia_id is None:
        await ctx.send(f"❌ Insignia '{insignia_identifier}' does not exist. Please provide its ID or exact name.")
        return

    # Pop the insignia using its actual ID key
    insignias.pop(found_insignia_id)
    save_insignias(insignias)

    # Remove insignia from all users who possess it
    user_insignias_data = load_user_insignias()
    users_affected_count = 0
    for user_id in list(user_insignias_data.keys()):  # Iterate over a copy
        user_data = user_insignias_data[user_id]
        if 'insignias' in user_data:
            original_count = len(user_data['insignias'])
            # FIX: Correctly filter out the deleted insignia
            user_data['insignias'] = [
                ui for ui in user_data['insignias'] if ui['achievement'] != found_insignia_id
            ]
            if len(user_data['insignias']) < original_count:
                users_affected_count += (original_count - len(user_data['insignias']))
            # If user has no more insignias, optionally remove their entry
            if not user_data['insignias']:
                del user_insignias_data[user_id]
    save_user_insignias(user_insignias_data)

    embed = discord.Embed(
        title="🗑️ Insignia Deleted!",
        description=f"The insignia **'{insignia_to_delete['name']}'** (ID: `{found_insignia_id}`) has been permanently deleted from the system.",
        color=discord.Color.dark_red()
    )
    embed.add_field(name="Rarity", value=insignia_to_delete['rarity'], inline=True)
    embed.add_field(name="Removed from Users", value=f"{users_affected_count} users", inline=True)
    embed.set_footer(text=f"Deleted by {ctx.author.display_name}")
    await ctx.send(embed=embed)
    logger.info(
        f"Admin {ctx.author.name} deleted insignia '{insignia_to_delete['name']}' (ID: {found_insignia_id}, removed from {users_affected_count} users)")


# --- New Admin Command: send_embed (REVISED) ---
@bot.command(name='send_embed')
@commands.has_permissions(administrator=True)
async def send_embed(ctx, channel: discord.TextChannel, title: str, color_hex: str, description: str = None, *,
                     fields_json: str = None):
    """
    Sends a custom embedded message to a specified text channel.
    Usage: .send_embed <#channel> "Title of Embed" <hex_color> [description] [fields_json=JSON_STRING]
    - <#channel>: The channel to send the embed to (mention it directly).
    - "Title of Embed": The title of the embed (wrap in quotes if it has spaces).
    - <hex_color>: A hexadecimal color code (e.g., #FF0000 for red, #00FF00 for green).
    - [description]: Optional description for the embed. If it contains spaces, it MUST be wrapped in quotes.
                     This parameter takes all text until the 'fields_json=' keyword.
    - [fields_json=JSON_STRING]: Optional keyword argument for embed fields. Example:
      `fields_json='[{"name": "Field 1", "value": "Value 1", "inline": true}, {"name": "Field 2", "value": "Value 2"}]'`
      The entire JSON string (including outer brackets and quotes) MUST be wrapped in single quotes for the bot to parse it correctly as one argument.
      If a field has inline: true/false, the value must be lowercase.
    """
    try:
        # Convert hex color string to integer
        color_int = int(color_hex.replace("#", ""), 16)

        embed = discord.Embed(
            title=title,
            description=description,
            color=color_int
        )

        if fields_json:
            # Attempt to strip surrounding quotes if present (e.g., from '{"key":"value"}')
            # This makes the command slightly more forgiving if users copy/paste from examples.
            if fields_json.startswith("'") and fields_json.endswith("'"):
                fields_json = fields_json[1:-1]
            elif fields_json.startswith('"') and fields_json.endswith('"'):
                fields_json = fields_json[1:-1]

            try:
                fields = json.loads(fields_json)
                if not isinstance(fields, list):
                    await ctx.send(
                        "❌ `fields_json` must be a JSON array of objects. Example: `[{\"name\": \"F\", \"value\": \"V\"}]`")
                    return
                for field in fields:
                    if not isinstance(field, dict) or "name" not in field or "value" not in field:
                        await ctx.send(
                            "❌ Each field in `fields_json` must be an object with 'name' and 'value' keys. Example: `{\"name\": \"F\", \"value\": \"V\"}`")
                        return
                    embed.add_field(
                        name=field["name"],
                        value=field["value"],
                        inline=field.get("inline", False)  # Default to False if not specified
                    )
            except json.JSONDecodeError as e:
                await ctx.send(
                    f"❌ Invalid JSON format for `fields_json`: `{e}`. Please check your JSON syntax. Remember to wrap the entire JSON string in single quotes, e.g., `fields_json='[{{\"name\": \"Field\", \"value\": \"Value\"}}]'`")
                return
            except Exception as e:
                await ctx.send(f"❌ An error occurred while parsing fields: {e}")
                return

        await channel.send(embed=embed)
        await ctx.send(f"✅ Embedded message sent to {channel.mention}!")
        logger.info(f"Admin {ctx.author.name} sent an embed to {channel.name} (ID: {channel.id}). Title: '{title}'")

    except ValueError:
        await ctx.send("❌ Invalid hex color code. Please use a format like `#FF0000` or `FF0000`.")
    except Exception as e:
        await ctx.send(f"❌ An unexpected error occurred: {e}")
        logger.exception(f"Error in send_embed command:")


# --- User Commands ---
@bot.command(name='insg', aliases=['insignias'])
async def view_insignias(ctx, user: discord.Member = None):
    """
    View insignias for yourself or another user.
    Usage: .insg [@user]
    """
    target_user = user or ctx.author
    insignias_master_list = load_insignias()
    user_insignias_data = load_user_insignias()
    user_id = str(target_user.id)

    user_owned_insignias_entries = user_insignias_data.get(user_id, {}).get('insignias', [])

    user_owned_insignias_resolved = []
    for entry in user_owned_insignias_entries:
        insignia_id = entry.get('achievement')  # Use .get to safely access
        if insignia_id and insignia_id in insignias_master_list:
            resolved_insignia = insignias_master_list[insignia_id].copy()
            if 'id' not in resolved_insignia:
                resolved_insignia['id'] = insignia_id
            resolved_insignia['granted_at'] = entry.get('granted_at', 'N/A')
            user_owned_insignias_resolved.append(resolved_insignia)
        else:
            logger.warning(f"User {user_id} has insignia with unknown or missing ID: {insignia_id}. Entry: {entry}")

    if not user_owned_insignias_resolved:
        embed = discord.Embed(
            title=f"💎 {target_user.display_name}'s Insignias",
            description="No insignias unlocked yet!",
            color=0x808080  # Grey
        )
        await ctx.send(embed=embed)
        return

    # Group insignias by rarity for display
    rarity_groups = {rarity_name: [] for rarity_name in RARITIES.keys()}
    for insignia in user_owned_insignias_resolved:
        # Ensure the insignia has a valid rarity, default to Mundane if not found to prevent errors
        rarity_key = insignia.get('rarity', 'Mundane')
        if rarity_key not in RARITIES:
            rarity_key = 'Mundane'  # Fallback
        rarity_groups[rarity_key].append(insignia)

    embed = discord.Embed(
        title=f"💎 {target_user.display_name}'s Insignias",
        description=f"Total insignias: {len(user_owned_insignias_resolved)}",
        color=target_user.color if target_user.color != discord.Color.Color.default() else discord.Color.blue()
    )

    # Sort rarity groups by predefined order
    sorted_rarities = sorted(RARITIES.items(), key=lambda item: item[1]['order'])

    for rarity_name, rarity_data in sorted_rarities:
        if rarity_groups[rarity_name]:
            insignia_list = [
                f"{rarity_data['emoji']} {insignia['name']} (`{insignia['id']}`)"
                for insignia in rarity_groups[rarity_name]
            ]
            embed.add_field(
                name=f"{rarity_data['emoji']} {rarity_name} ({len(rarity_groups[rarity_name])})",
                value='\n'.join(insignia_list),
                inline=False
            )

    embed.set_thumbnail(url=target_user.avatar.url if target_user.avatar else target_user.default_avatar.url)
    await ctx.send(embed=embed)


@bot.command(name='info')
async def insignia_info(ctx, *, insignia_identifier: str):
    """
    Get detailed information about a specific insignia using its ID (3-digit) or exact name.
    Usage: .info <insignia_id_or_name>
    """
    insignias = load_insignias()

    found_insignia_id, insignia = find_insignia(insignias, insignia_identifier)

    if found_insignia_id is None:
        await ctx.send(f"❌ Insignia '{insignia_identifier}' does not exist. Please provide its ID or exact name.")
        return

    rarity_info = RARITIES[insignia['rarity']]
    user_insignias_data = load_user_insignias()

    # Calculate holders count
    holders_count = 0
    for user_data in user_insignias_data.values():
        if 'insignias' in user_data and any(
                ui['achievement'] == found_insignia_id for ui in user_data['insignias']):
            holders_count += 1

    embed = discord.Embed(
        title=f"// {insignia['name']}",
        description=insignia['description'],
        color=rarity_info['color']
    )
    embed.add_field(name="ID", value=f"`{found_insignia_id}`", inline=False)
    embed.add_field(name="Rarity", value=f"{rarity_info['emoji']} {insignia['rarity']}", inline=True)
    embed.add_field(name="Holders", value=str(holders_count), inline=True)

    # Parse the date for cleaner formatting
    created_date = datetime.fromisoformat(insignia['created_at'])
    embed.add_field(name="Created", value=created_date.strftime('%Y-%m-%d'), inline=True)

    creator_id = int(insignia['created_by'])
    creator = bot.get_user(creator_id) or await bot.fetch_user(creator_id)  # Try get_user first, then fetch
    if creator:
        embed.set_footer(text=f"Created by {creator.display_name}")
    else:
        embed.set_footer(text=f"Created by unknown user (ID: {insignia['created_by']})")

    await ctx.send(embed=embed)


@bot.command(name='list')
async def list_insignias(ctx, rarity: str = None):
    """
    List all available insignias or filter by rarity.
    Usage: .list [rarity_type]
    Example: .list Superior
    """
    insignias = load_insignias()
    if not insignias:
        await ctx.send("❌ No insignias have been created yet!")
        return

    embed_color = 0x00BFFF  # Default blue
    filtered_insignias = []
    target_rarity_name = None

    if rarity:
        rarity_title = rarity.title()
        if rarity_title not in RARITIES:
            valid_rarities = ', '.join(RARITIES.keys())
            await ctx.send(f"❌ Invalid rarity! Valid rarities are: {valid_rarities}")
            return

        target_rarity_name = rarity_title
        embed_color = RARITIES[rarity_title]['color']
        filtered_insignias = [ins for ins in insignias.values() if ins['rarity'] == rarity_title]

        if not filtered_insignias:
            await ctx.send(f"❌ No insignias found for rarity '{rarity.title()}'!")
            return
    else:
        filtered_insignias = list(insignias.values())

    # Group and sort insignias
    rarity_groups = {r: [] for r in RARITIES.keys()}
    for insignia in filtered_insignias:
        rarity_groups[insignia['rarity']].append(insignia)

    base_title = "📋 All Insignias" if not rarity else f"📋 {rarity.title()} Insignias"

    embeds = []
    current_embed = None
    current_embed_chars = 0

    sorted_rarities = sorted(RARITIES.items(), key=lambda item: item[1]['order'])

    def new_embed(is_continued=False):
        nonlocal current_embed_chars
        title_suffix = " (continued)" if is_continued else ""
        new_emb = discord.Embed(title=f"{base_title}{title_suffix}", color=embed_color)
        current_embed_chars = len(new_emb.title) + len(new_emb.description or '')  # Reset char count
        return new_emb

    for rarity_name, rarity_data in sorted_rarities:
        if rarity_groups[rarity_name]:
            if target_rarity_name is None or rarity_name == target_rarity_name:
                sorted_rarity_insignias = sorted(rarity_groups[rarity_name], key=lambda x: x['name'].lower())

                current_field_lines = []
                # Initial field name for this rarity block
                field_base_name = f"{rarity_data['emoji']} {rarity_name} ({len(sorted_rarity_insignias)})"
                field_counter = 0

                for ins in sorted_rarity_insignias:
                    line = f"• **{ins['name']}** (`{ins['id']}`) - *{ins['description']}*"

                    # Check current embed and field limits
                    # Max field value length is 1024, max embed chars is 6000, max fields is 25
                    # We'll use a slightly smaller limit for safety
                    if not current_embed:
                        current_embed = new_embed()
                        embeds.append(current_embed)

                    # Simulate adding the current line to see if it exceeds limits
                    temp_field_value = '\n'.join(current_field_lines + [line])
                    field_name_for_check = f"{field_base_name}"
                    if field_counter > 0:
                        field_name_for_check += f" (Cont. {field_counter})"

                    # Check if adding this line (and potentially starting a new field/embed) is needed
                    if len(temp_field_value) > 1000 or current_embed_chars + len(field_name_for_check) + len(
                            temp_field_value) > 5800 or len(current_embed.fields) >= 25:
                        # If current_field_lines has content, add it as a field
                        if current_field_lines:
                            current_embed.add_field(
                                name=f"{field_base_name}{' (Cont. ' + str(field_counter) + ')' if field_counter > 0 else ''}",
                                value='\n'.join(current_field_lines),
                                inline=False
                            )
                            current_embed_chars += len(field_base_name) + len('\n'.join(current_field_lines))
                            field_counter += 1  # Increment for the next field for this rarity

                        # Start a new embed if the current one is too full
                        if len(current_embed.fields) >= 25 or current_embed_chars + len(field_name_for_check) + len(
                                temp_field_value) > 5800:
                            current_embed = new_embed(is_continued=True)
                            embeds.append(current_embed)

                        current_field_lines = [line]  # Start new field with current line
                    else:
                        current_field_lines.append(line)

                # Add any remaining lines for this rarity as a field
                if current_field_lines:
                    if not current_embed:  # Fallback for very small results
                        current_embed = new_embed()
                        embeds.append(current_embed)

                    current_embed.add_field(
                        name=f"{field_base_name}{' (Cont. ' + str(field_counter) + ')' if field_counter > 0 else ''}",
                        value='\n'.join(current_field_lines),
                        inline=False
                    )
                    current_embed_chars += len(field_base_name) + len('\n'.join(current_field_lines))

    if not embeds or (len(embeds) == 1 and not embeds[0].fields and not embeds[0].description):
        await ctx.send(f"❌ No insignias found with the specified criteria.")
        return

    # Send all embeds
    for embed in embeds:
        await ctx.send(embed=embed)


@bot.command(name='search')
async def search_insignia(ctx, *, query: str):
    """
    Search for insignias by name, description, or ID.
    Usage: .search <query>
    """
    insignias = load_insignias()
    if not insignias:
        await ctx.send("❌ No insignias have been created yet!")
        return

    query_lower = query.lower()
    found_insignias = []

    for insignia_id, insignia_data in insignias.items():
        if query_lower in insignia_data['name'].lower() or \
                query_lower in insignia_data['description'].lower() or \
                query_lower in insignia_id.lower():
            found_insignias.append(insignia_data)

    if not found_insignias:
        await ctx.send(f"🔍 No insignias found matching '{query}'.")
        return

    # Group by rarity and sort
    rarity_groups = {r: [] for r in RARITIES.keys()}
    for insignia in found_insignias:
        rarity_groups[insignia['rarity']].append(insignia)

    embeds = []
    current_embed = None
    current_embed_chars = 0
    base_title = f"🔍 Insignia Search Results for '{query}'"

    def new_search_embed(is_continued=False):
        nonlocal current_embed_chars
        title_suffix = " (Cont.)" if is_continued else ""
        desc = f"Found {len(found_insignias)} insignia(s):" if not is_continued else ""
        new_emb = discord.Embed(
            title=f"{base_title}{title_suffix}",
            description=desc,
            color=discord.Color.gold()
        )
        current_embed_chars = len(new_emb.title) + len(new_emb.description or '')
        return new_emb

    sorted_rarities = sorted(RARITIES.items(), key=lambda item: item[1]['order'])

    for rarity_name, rarity_data in sorted_rarities:
        if rarity_name in rarity_groups and rarity_groups[rarity_name]:
            sorted_rarity_insignias = sorted(rarity_groups[rarity_name], key=lambda x: x['name'].lower())

            current_field_lines = []
            field_base_name = f"{rarity_data['emoji']} {rarity_name}"
            field_counter = 0

            for ins in sorted_rarity_insignias:
                line = f"• **{ins['name']}** (`{ins['id']}`) - *{ins['description']}*"

                if not current_embed:
                    current_embed = new_search_embed()
                    embeds.append(current_embed)

                # Simulate adding the current line to see if it exceeds limits
                temp_field_value = '\n'.join(current_field_lines + [line])
                field_name_for_check = f"{field_base_name}"
                if field_counter > 0:
                    field_name_for_check += f" (Cont. {field_counter})"

                if len(temp_field_value) > 950 or current_embed_chars + len(field_name_for_check) + len(
                        temp_field_value) > 5800 or len(current_embed.fields) >= 25:
                    if current_field_lines:
                        current_embed.add_field(
                            name=f"{field_base_name}{' (Cont. ' + str(field_counter) + ')' if field_counter > 0 else ''}",
                            value='\n'.join(current_field_lines),
                            inline=False
                        )
                        current_embed_chars += len(field_base_name) + len('\n'.join(current_field_lines))
                        field_counter += 1

                    if len(current_embed.fields) >= 25 or current_embed_chars + len(field_name_for_check) + len(
                            temp_field_value) > 5800:
                        current_embed = new_search_embed(is_continued=True)
                        embeds.append(current_embed)

                    current_field_lines = [line]
                else:
                    current_field_lines.append(line)

            if current_field_lines:
                if not current_embed:
                    current_embed = new_search_embed()
                    embeds.append(current_embed)

                current_embed.add_field(
                    name=f"{field_base_name}{' (Cont. ' + str(field_counter) + ')' if field_counter > 0 else ''}",
                    value='\n'.join(current_field_lines),
                    inline=False
                )
                current_embed_chars += len(field_base_name) + len('\n'.join(current_field_lines))

    if not embeds:
        await ctx.send(f"🔍 No insignias found matching '{query}'.")
        return

    for embed in embeds:
        await ctx.send(embed=embed)


@bot.command(name='top', aliases=['leaderboard', 'lb'])
async def insignia_leaderboard(ctx, limit: int = 10):
    """
    Shows the leaderboard of users with the most insignias.
    Usage: .top [limit]
    Example: .top 5
    """
    user_insignias_data = load_user_insignias()

    user_counts = {}
    for user_id, data in user_insignias_data.items():
        if 'insignias' in data and data['insignias']:
            user_counts[user_id] = len(data['insignias'])

    if not user_counts:
        await ctx.send("❌ No users have insignias yet, so no leaderboard can be displayed!")
        return

    sorted_users = sorted(user_counts.items(), key=lambda item: item[1], reverse=True)

    leaderboard_description = []
    for i, (user_id, count) in enumerate(sorted_users[:limit]):
        try:
            user = await bot.fetch_user(int(user_id))
            leaderboard_description.append(f"**{i + 1}.** {user.mention} - {count} insignia(s)")
        except discord.NotFound:
            leaderboard_description.append(f"**{i + 1}.** Unknown User ({user_id}) - {count} insignia(s)")
        except Exception as e:
            logger.error(f"Error fetching user {user_id} for leaderboard: {e}")
            leaderboard_description.append(f"**{i + 1}.** Error User ({user_id}) - {count} insignia(s)")

    if not leaderboard_description:
        await ctx.send("❌ Could not generate leaderboard. No valid user data found.")
        return

    embed = discord.Embed(
        title="🏆 Insignia Leaderboard",
        description='\n'.join(leaderboard_description),
        color=discord.Color.gold()
    )
    embed.set_footer(text=f"Top {len(leaderboard_description)} users")
    await ctx.send(embed=embed)


# --- Bot Run ---
def main():
    discord_token = os.getenv('DISCORD_TOKEN')
    if discord_token is None:
        logger.warning("DISCORD_TOKEN environment variable not found. Prompting for token.")
        discord_token = input("Enter your Discord bot token: ")
        if not discord_token:
            logger.critical("No Discord token provided. Exiting.")
            return

    # Start Flask server in a separate thread
    flask_thread = threading.Thread(target=run_flask)
    flask_thread.daemon = True  # Allow main program to exit even if thread is running
    flask_thread.start()

    logger.info("Starting bot...")
    try:
        bot.run(discord_token)
    except discord.LoginFailure:
        logger.critical("Failed to log in: Improper token has been passed.")
    except Exception as e:
        logger.critical(f"An unexpected error occurred during bot startup: {e}")


if __name__ == "__main__":
    main()