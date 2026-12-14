<?php
/**
 * Settings > Mr. AI Marketer: create, copy, replace or remove the connection key.
 *
 * @package Mr_AI_Marketer_Publisher
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class Mraim_Admin {

	const PAGE = 'mr-ai-marketer-publisher';

	public static function init() {
		add_action( 'admin_menu', array( __CLASS__, 'add_page' ) );
		add_action( 'admin_post_mraim_create_key', array( __CLASS__, 'create_key' ) );
		add_action( 'admin_post_mraim_remove_key', array( __CLASS__, 'remove_key' ) );
	}

	public static function add_page() {
		add_options_page( 'Mr. AI Marketer', 'Mr. AI Marketer', 'manage_options', self::PAGE, array( __CLASS__, 'render' ) );
	}

	public static function action_links( $links ) {
		array_unshift( $links, sprintf( '<a href="%s">%s</a>', esc_url( self::url() ), esc_html__( 'Connect', 'mr-ai-marketer-publisher' ) ) );
		return $links;
	}

	private static function url() {
		return admin_url( 'options-general.php?page=' . self::PAGE );
	}

	private static function guard( $action ) {
		if ( ! current_user_can( 'manage_options' ) ) {
			wp_die( esc_html__( 'Only an administrator can manage this connection.', 'mr-ai-marketer-publisher' ), 403 );
		}
		check_admin_referer( $action );
	}

	public static function create_key() {
		self::guard( 'mraim_create_key' );
		Mraim_Auth::create_key();
		wp_safe_redirect( self::url() );
		exit;
	}

	public static function remove_key() {
		self::guard( 'mraim_remove_key' );
		Mraim_Auth::remove_key();
		wp_safe_redirect( self::url() );
		exit;
	}

	private static function button( $action, $label, $class, $confirm = '' ) {
		?>
		<form method="post" action="<?php echo esc_url( admin_url( 'admin-post.php' ) ); ?>" style="display:inline-block;margin-right:8px"
			<?php if ( $confirm ) : ?>
				onsubmit="return confirm(<?php echo esc_attr( wp_json_encode( $confirm ) ); ?>)"
			<?php endif; ?>
		>
			<input type="hidden" name="action" value="<?php echo esc_attr( $action ); ?>">
			<?php wp_nonce_field( $action ); ?>
			<button type="submit" class="button <?php echo esc_attr( $class ); ?>"><?php echo esc_html( $label ); ?></button>
		</form>
		<?php
	}

	public static function render() {
		$connection = Mraim_Auth::connection();
		?>
		<div class="wrap">
			<h1>Mr. AI Marketer</h1>
			<?php if ( ! $connection ) : ?>
				<p><?php esc_html_e( 'Create a connection key, then paste it into Mr. AI Marketer under Distribute > Blog sites.', 'mr-ai-marketer-publisher' ); ?></p>
				<?php self::button( 'mraim_create_key', __( 'Create connection key', 'mr-ai-marketer-publisher' ), 'button-primary' ); ?>
				<?php
			else :
				$user = get_userdata( (int) $connection['user_id'] );
				?>
				<p><?php esc_html_e( 'Paste both of these into Mr. AI Marketer under Distribute > Blog sites.', 'mr-ai-marketer-publisher' ); ?></p>
				<table class="form-table" role="presentation">
					<tr>
						<th scope="row"><label for="mraim-url"><?php esc_html_e( 'Website address', 'mr-ai-marketer-publisher' ); ?></label></th>
						<td><input id="mraim-url" class="regular-text code" type="text" readonly value="<?php echo esc_attr( home_url() ); ?>" onfocus="this.select()"></td>
					</tr>
					<tr>
						<th scope="row"><label for="mraim-key"><?php esc_html_e( 'Connection key', 'mr-ai-marketer-publisher' ); ?></label></th>
						<td>
							<input id="mraim-key" class="large-text code" type="password" autocomplete="off" readonly value="<?php echo esc_attr( $connection['key'] ); ?>"
								onfocus="this.type='text';this.select()" onblur="this.type='password'">
							<p class="description"><?php esc_html_e( 'Click the field to show and select the key. Anyone who has it can publish posts here, so treat it like a password.', 'mr-ai-marketer-publisher' ); ?></p>
						</td>
					</tr>
					<tr>
						<th scope="row"><?php esc_html_e( 'Posts appear as written by', 'mr-ai-marketer-publisher' ); ?></th>
						<td><?php echo esc_html( $user ? $user->display_name : __( 'a user who no longer exists; create a new key', 'mr-ai-marketer-publisher' ) ); ?></td>
					</tr>
					<tr>
						<th scope="row"><?php esc_html_e( 'Last used', 'mr-ai-marketer-publisher' ); ?></th>
						<td><?php echo esc_html( $connection['last_used'] ? wp_date( get_option( 'date_format' ) . ' ' . get_option( 'time_format' ), $connection['last_used'] ) : __( 'Not yet', 'mr-ai-marketer-publisher' ) ); ?></td>
					</tr>
				</table>
				<?php
				self::button( 'mraim_create_key', __( 'Replace key', 'mr-ai-marketer-publisher' ), '', __( 'The current key stops working straight away. Replace it?', 'mr-ai-marketer-publisher' ) );
				self::button( 'mraim_remove_key', __( 'Disconnect', 'mr-ai-marketer-publisher' ), 'button-link-delete', __( 'Mr. AI Marketer will no longer be able to publish here. Posts already scheduled stay scheduled. Disconnect?', 'mr-ai-marketer-publisher' ) );
			endif;
			?>
		</div>
		<?php
	}
}
