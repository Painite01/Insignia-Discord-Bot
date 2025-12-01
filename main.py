import discord
from discord.ext import commands
import logging
from dotenv import load_dotenv
import os
import json
from datetime import datetime

# --- Basic Setup ---
load_dotenv()
token = os.getenv('DISCORD_TOKEN') # For production, load from .env

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s:%(levelname)s:%(name)s: %(message)s',
    handlers=[
        logging.FileHandler(filename='discord.log', encoding='utf-8', mode='w'),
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
    # Check if old format (list of dicts directly under user_id)
    # and convert to new format {'user_id': {'insignias': [...]}}
    migrated = False
    for user_id, user_data in list(data.items()): # Iterate over a copy to allow modification
        if isinstance(user_data, list) and all(isinstance(item, dict) for item in user_data):
            data[user_id] = {'insignias': user_data}
            logger.info(f"Migrated old user insignia data for {user_id}")
            migrated = True
    if migrated: # Only save if changes were made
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
        if insignia_id == identifier: # ID should be an exact 3-digit string
            return insignia_id, insignia_data

    # If not found by ID, try to find by name (case-insensitive)
    for insignia_id, insignia_data in insignias_data.items():
        if insignia_data['name'].lower() == identifier.lower():
            return insignia_id, insignia_data
    return None, None

# --- New Helper: Generate 3-digit ID ---
def generate_3_digit_id(insignias_data):
    """Generates a unique 3-digit string ID (e.g., '001', '042')"""
    for i in range(1, 1000): # Max 999 insignias
        new_id = f"{i:03d}" # Format as 001, 002, ..., 999
        if new_id not in insignias_data:
            return new_id
    return None # No available IDs

# --- Bot Events ---
@bot.event
async def on_ready():
    logger.info(f"Show Time, {bot.user.name}! | Currently connected to {len(bot.guilds)} server(s).")
    await bot.change_presence(activity=discord.Game(name=".helpinsg"))  # Set bot status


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
@bot.command(name='c') # Renamed from create_insignia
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
        'id': insignia_id, # Store the 3-digit ID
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

@bot.command(name='e') # Renamed from edit_insignia
@commands.has_permissions(administrator=True)
async def edit_insignia(ctx, insignia_identifier: str, new_name: str = None, new_rarity: str = None, *,
                        new_description: str = None):
    """
    Edit an existing insignia's name, rarity, or description (Admin only).
    Usage: .e <insignia_id_or_name> [new_name] [new_rarity] [new_description]
    Example: .e "001" "new name" Superior "updated description"
    """
    insignias = load_insignias()
    
    # ### CHANGE 2: Use helper to find insignia by ID or Name ###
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
        await ctx.send(f"ℹ️ No changes were specified or made for insignia '{insignia['name']}' (ID: `{found_insignia_id}`).")
        return
    
    insignias[found_insignia_id] = insignia # Update the dictionary entry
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
    logger.info(f"Admin {ctx.author.name} edited insignia: {insignia_identifier} (ID: {found_insignia_id}). Changes: {', '.join(changes)}")


@bot.command(name='g') # Renamed from grant_insignia
@commands.has_permissions(administrator=True)
async def grant_insignia(ctx, user: discord.Member, *, insignia_identifier: str):
    """
    Grant an insignia to a user (Admin only) using its ID or exact name.
    Usage: .g @user <insignia_id_or_name>
    """
    insignias = load_insignias()
    user_insignias_data = load_user_insignias()
    
    # ### CHANGE 3: Use helper to find insignia by ID or Name ###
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
        await ctx.send(f"❌ {user.display_name} already has the '{insignia['name']}' insignia (ID: `{found_insignia_id}`)!")
        return

    user_insignias_data[user_id].setdefault('insignias', []).append({
        'achievement': found_insignia_id, # Store the ID here
        'granted_by': str(ctx.author.id),
        'granted_at': datetime.now().isoformat()
    })
    save_user_insignias(user_insignias_data)
    rarity_info = RARITIES[insignia['rarity']]

    embed = discord.Embed(
        title="✨ Insignia Unlocked!",  # Using a standard sparkle emoji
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
    
    logger.info(f"Admin {ctx.author.name} granted insignia '{insignia['name']}' (ID: {found_insignia_id}) to {user.name}")

@bot.command(name='r') # Renamed from revoke_insignia
@commands.has_permissions(administrator=True)
async def revoke_insignia(ctx, user: discord.Member, *, insignia_identifier: str):
    """
    Revoke an insignia from a user (Admin only) using its ID or exact name.
    Usage: .r @user <insignia_id_or_name>
    """
    insignias = load_insignias()
    user_insignias_data = load_user_insignias()
    
    # ### CHANGE 4: Use helper to find insignia by ID or Name ###
    found_insignia_id, insignia = find_insignia(insignias, insignia_identifier)

    if found_insignia_id is None:
        await ctx.send(f"❌ Insignia '{insignia_identifier}' doesn't exist in the system.")
        return

    user_id = str(user.id)
    if user_id not in user_insignias_data or not user_insignias_data[user_id].get('insignias'):
        await ctx.send(f"❌ {user.display_name} has no insignias to revoke.")
        return

    original_insignia_count = len(user_insignias_data[user_id]['insignias'])
    # Filter by the found_insignia_id
    user_insignias_data[user_id]['insignias'] = [
        ui for ui in user_insignias_data[user_id]['insignias'] if ui['achievement'] != found_insignia_id
    ]

    if len(user_insignias_data[user_id]['insignias']) == original_insignia_count:
        await ctx.send(f"❌ {user.display_name} does not have the '{insignia['name']}' insignia (ID: `{found_insignia_id}`).")
        return

    save_user_insignias(user_insignias_data)

    embed = discord.Embed(
        title="⛔ Insignia Revoked!",
        description=f"The insignia **'{insignia['name']}'** (ID: `{found_insignia_id}`) has been revoked from {user.mention}.",
        color=discord.Color.red()
    )
    embed.set_footer(text=f"Revoked by {ctx.author.display_name}")
    await ctx.send(embed=embed)
    logger.info(f"Admin {ctx.author.name} revoked insignia '{insignia['name']}' (ID: {found_insignia_id}) from {user.name}")


@bot.command(name='d') # Renamed from delete_insignia
@commands.has_permissions(administrator=True)
async def delete_insignia(ctx, *, insignia_identifier: str):
    """
    Delete an insignia from the system and all users (Admin only) using its ID or exact name.
    Usage: .d <insignia_id_or_name>
    """
    insignias = load_insignias()
    
    # ### CHANGE 5: Use helper to find insignia by ID or Name ###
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
            user_data['insignias'] = [
                ui for ui in user_data['insignias'] if ui['achievement'] != found_insignia_id # Filter by ID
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


# --- User Commands ---
# ### FIX 3: Add Command Alias ###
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
    
    # Resolve insignia IDs to their full data
    user_owned_insignias_resolved = []
    for entry in user_owned_insignias_entries:
        insignia_id = entry['achievement']
        if insignia_id in insignias_master_list:
            resolved_insignia = insignias_master_list[insignia_id].copy()
            # It's good practice to ensure 'id' is present in the resolved insignia for consistency
            if 'id' not in resolved_insignia:
                resolved_insignia['id'] = insignia_id
            resolved_insignia['granted_at'] = entry.get('granted_at', 'N/A') # Add granted_at for potential display
            user_owned_insignias_resolved.append(resolved_insignia)
        else:
            logger.warning(f"User {user_id} has insignia with unknown ID: {insignia_id}")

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
        rarity_groups[insignia['rarity']].append(insignia)

    embed = discord.Embed(
        title=f"💎 {target_user.display_name}'s Insignias",
        description=f"Total insignias: {len(user_owned_insignias_resolved)}",
        color=target_user.color if target_user.color != discord.Color.default() else discord.Color.blue()
    )

    # Sort rarity groups by predefined order
    sorted_rarities = sorted(RARITIES.items(), key=lambda item: item[1]['order'])

    for rarity_name, rarity_data in sorted_rarities:
        if rarity_groups[rarity_name]:
            insignia_list = [
                f"{rarity_data['emoji']} {insignia['name']} (`{insignia['id']}`)" # Show ID in view
                for insignia in rarity_groups[rarity_name]
            ]
            embed.add_field(
                name=f"{rarity_data['emoji']} {rarity_name} ({len(rarity_groups[rarity_name])})",
                value='\n'.join(insignia_list),
                inline=False
            )

    embed.set_thumbnail(url=target_user.avatar.url if target_user.avatar else target_user.default_avatar.url)
    await ctx.send(embed=embed)


@bot.command(name='info') # Renamed from insignia_info
async def insignia_info(ctx, *, insignia_identifier: str):
    """
    Get detailed information about a specific insignia using its ID (3-digit) or exact name.
    Usage: .info <insignia_id_or_name>
    """
    insignias = load_insignias()
    
    # ### CHANGE 6: Use helper to find insignia by ID or Name ###
    found_insignia_id, insignia = find_insignia(insignias, insignia_identifier)

    if found_insignia_id is None:
        await ctx.send(f"❌ Insignia '{insignia_identifier}' does not exist. Please provide its ID or exact name.")
        return

    rarity_info = RARITIES[insignia['rarity']]
    user_insignias_data = load_user_insignias()

    # Calculate holders count
    holders_count = 0
    for user_data in user_insignias_data.values():
        if 'insignias' in user_data and any(ui['achievement'] == found_insignia_id for ui in user_data['insignias']): # Check against ID
            holders_count += 1

    embed = discord.Embed(
        title=f"// {insignia['name']}",
        description=insignia['description'],
        color=rarity_info['color']
    )
    embed.add_field(name="ID", value=f"`{found_insignia_id}`", inline=False) # Display the ID
    embed.add_field(name="Rarity", value=f"{rarity_info['emoji']} {insignia['rarity']}", inline=True)
    embed.add_field(name="Holders", value=str(holders_count), inline=True)

    # Parse the date for cleaner formatting
    created_date = datetime.fromisoformat(insignia['created_at'])
    embed.add_field(name="Created", value=created_date.strftime('%Y-%m-%d'), inline=True)

    # Optionally, show who created it if the user is an admin or if it's generally public
    creator = bot.get_user(int(insignia['created_by']))
    if creator:
         embed.set_footer(text=f"Created by {creator.display_name}")
    else:
        embed.set_footer(text=f"Created by ID: {insignia['created_by']}")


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

    title = "📋 All Insignias" if not rarity else f"📋 {rarity.title()} Insignias"
    
    # We might need multiple embeds if there's too much content
    embeds = []
    current_embed = discord.Embed(title=title, color=embed_color)
    current_embed_chars = len(title)  # Track total characters in current embed
    
    sorted_rarities = sorted(RARITIES.items(), key=lambda item: item[1]['order'])

    for rarity_name, rarity_data in sorted_rarities:
        if rarity_groups[rarity_name]:
            # Only process if this rarity was explicitly requested OR if listing all
            if target_rarity_name is None or rarity_name == target_rarity_name:
                # Sort insignias within rarity by name
                sorted_rarity_insignias = sorted(rarity_groups[rarity_name], key=lambda x: x['name'].lower())
                
                field_name = f"{rarity_data['emoji']} {rarity_name} ({len(rarity_groups[rarity_name])})"
                field_lines = []
                
                for ins in sorted_rarity_insignias:
                    line = f"• **{ins['name']}** (`{ins['id']}`) - *{ins['description']}*"
                    
                    # Check if adding this line would exceed field limit (1024 chars)
                    current_field_length = len('\n'.join(field_lines))
                    if current_field_length + len(line) + 1 > 1024:  # +1 for newline
                        # Current field is full, add it to embed
                        if field_lines:
                            field_value = '\n'.join(field_lines)
                            
                            # Check if adding this field would exceed embed limit (6000 chars total)
                            if current_embed_chars + len(field_name) + len(field_value) > 5800:  # Safety margin
                                # Current embed is full, save it and start new one
                                embeds.append(current_embed)
                                current_embed = discord.Embed(title=f"{title} (continued)", color=embed_color)
                                current_embed_chars = len(title) + 12  # "(continued)"
                            
                            current_embed.add_field(name=field_name, value=field_value, inline=False)
                            current_embed_chars += len(field_name) + len(field_value)
                            
                            # Start new field for continuation
                            field_name = f"{rarity_data['emoji']} {rarity_name} (cont.)"
                            field_lines = []
                    
                    field_lines.append(line)
                
                # Add remaining lines as a field
                if field_lines:
                    field_value = '\n'.join(field_lines)
                    
                    # Check if adding this field would exceed embed limit
                    if current_embed_chars + len(field_name) + len(field_value) > 5800:
                        embeds.append(current_embed)
                        current_embed = discord.Embed(title=f"{title} (continued)", color=embed_color)
                        current_embed_chars = len(title) + 12
                    
                    current_embed.add_field(name=field_name, value=field_value, inline=False)
                    current_embed_chars += len(field_name) + len(field_value)

    # Add the last embed if it has fields
    if len(current_embed.fields) > 0:
        embeds.append(current_embed)

    if not embeds:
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
           query_lower in insignia_id.lower(): # Search by ID too
            found_insignias.append(insignia_data)

    if not found_insignias:
        await ctx.send(f"🔍 No insignias found matching '{query}'.")
        return

    # Group by rarity for better display and sort
    rarity_groups = {r: [] for r in RARITIES.keys()}
    for insignia in found_insignias:
        rarity_groups[insignia['rarity']].append(insignia)

    embeds_to_send = []
    current_embed = None
    current_field_lines = []
    current_field_rarity_name = None
    field_counter_for_rarity = {}

    sorted_rarities = sorted(RARITIES.items(), key=lambda item: item[1]['order'])

    for rarity_name, rarity_data in sorted_rarities:
        if rarity_name in rarity_groups and rarity_groups[rarity_name]:
            sorted_rarity_insignias = sorted(rarity_groups[rarity_name], key=lambda x: x['name'].lower())
            rarity_total_count = len(sorted_rarity_insignias)
            field_counter_for_rarity[rarity_name] = 0

            for ins in sorted_rarity_insignias:
                line = f"• {rarity_data['emoji']} **{ins['name']}** (`{ins['id']}`) - *{ins['description']}*"
                
                if current_embed is None:
                    current_embed = discord.Embed(
                        title=f"🔍 Insignia Search Results for '{query}'",
                        description=f"Found {len(found_insignias)} insignia(s):",
                        color=discord.Color.gold()
                    )
                    embeds_to_send.append(current_embed)

                simulated_field_content = "\n".join(current_field_lines + [line])

                if (len(simulated_field_content) > 950 or
                    len(current_embed.fields) >= 25 or
                    (len(current_embed.fields) > 0 and len(current_embed.description or '') + sum(len(f.name) + len(f.value) for f in current_embed.fields) + len(simulated_field_content) > 5800)):
                    
                    if current_field_lines:
                        field_name_prefix = f"{rarity_data['emoji']} {current_field_rarity_name}"
                        field_name_suffix = f" ({rarity_total_count} total)"
                        if field_counter_for_rarity[current_field_rarity_name] > 0:
                            field_name_suffix += f" (Cont. {field_counter_for_rarity[current_field_rarity_name] + 1})"
                        
                        field_name = f"{field_name_prefix} {field_name_suffix}"
                        current_embed.add_field(name=field_name, value="\n".join(current_field_lines), inline=False)
                        field_counter_for_rarity[current_field_rarity_name] += 1
                    
                    current_field_lines = []

                    if len(current_embed.fields) >= 25 or (len(current_embed.description or '') + sum(len(f.name) + len(f.value) for f in current_embed.fields) > 5800):
                        current_embed = discord.Embed(
                            title=f"🔍 Insignia Search Results for '{query}' (Cont.)",
                            color=discord.Color.gold()
                        )
                        embeds_to_send.append(current_embed)
                
                current_field_lines.append(line)
                current_field_rarity_name = rarity_name

            if current_field_lines:
                field_name_prefix = f"{rarity_data['emoji']} {current_field_rarity_name}"
                field_name_suffix = f" ({rarity_total_count} total)"
                if field_counter_for_rarity[current_field_rarity_name] > 0:
                    field_name_suffix += f" (Cont. {field_counter_for_rarity[current_field_rarity_name] + 1})"
                
                field_name = f"{field_name_prefix} {field_name_suffix}"
                current_embed.add_field(name=field_name, value="\n".join(current_field_lines), inline=False)
                field_counter_for_rarity[current_field_rarity_name] += 1
                current_field_lines = []

    if embeds_to_send and not embeds_to_send[0].fields and embeds_to_send[0].description == f"Found {len(found_insignias)} insignia(s):": # Handle case where initial embed might be empty if all results are too long for first field and new embed is made
        if len(embeds_to_send) > 1:
            embeds_to_send.pop(0) # Remove empty initial embed
        else: # If it's the only embed and still empty (shouldn't happen with this logic but as a safety)
            await ctx.send(f"🔍 No insignias found matching '{query}'.")
            return

    for embed in embeds_to_send:
        await ctx.send(embed=embed)


@bot.command(name='top', aliases=['leaderboard', 'lb'])
async def insignia_leaderboard(ctx, limit: int = 10):
    """
    Shows the leaderboard of users with the most insignias.
    Usage: .top [limit]
    Example: .top 5
    """
    user_insignias_data = load_user_insignias()

    # Calculate insignia counts for each user, ensuring they have the 'insignias' key
    user_counts = {}
    for user_id, data in user_insignias_data.items():
        if 'insignias' in data and data['insignias']: # Only count if 'insignias' exists and is not empty
            user_counts[user_id] = len(data['insignias'])

    if not user_counts:
        await ctx.send("❌ No users have insignias yet, so no leaderboard can be displayed!")
        return

    # Sort users by insignia count in descending order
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
    # Attempt to load token from .env, if not found, prompt for it
    discord_token = os.getenv('DISCORD_TOKEN')
    if discord_token is None:
        logger.warning("DISCORD_TOKEN environment variable not found. Prompting for token.")
        discord_token = input("Enter your Discord bot token: ")
        if not discord_token:
            logger.critical("No Discord token provided. Exiting.")
            return

    logger.info("Starting bot...")
    try:
        bot.run(discord_token)
    except discord.LoginFailure:
        logger.critical("Failed to log in: Improper token has been passed.")
    except Exception as e:
        logger.critical(f"An unexpected error occurred during bot startup: {e}")


if __name__ == "__main__":
    main()